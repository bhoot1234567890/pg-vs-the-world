#!/usr/bin/env python3
"""01 ─ Document DB: MongoDB vs Postgres JSONB

FAIRNESS NOTE: The nested country query now uses an expression index on
doc->'metadata'->>'country'. Previously this was doing a sequential scan
while MongoDB had an indexed lookup — the 72× "Mongo win" was actually
measuring index-vs-scan, not BSON-vs-JSONB."""
import time, random
import pymongo
import psycopg2

DB = "dbname=stack_compare user=postgres host=/tmp"
MONGO_URI = "mongodb://localhost:27017"

def setup_traditional():
    client = pymongo.MongoClient(MONGO_URI)
    db = client.stack_compare
    coll = db.documents
    return coll

def setup_postgres():
    conn = psycopg2.connect(DB)
    return conn

# ─── Benchmarks ────────────────────────────────────────────

def bench_mongo_reads(coll, n=1000):
    ids = [random.randint(1, 100000) for _ in range(n)]
    t0 = time.perf_counter()
    for docid in ids:
        _ = coll.find_one({"_id": docid})
    return time.perf_counter() - t0

def bench_mongo_query(coll, n=100):
    t0 = time.perf_counter()
    for _ in range(n):
        results = coll.find({"action": "purchase", "category": "electronics"}).limit(50)
        _ = list(results)
    return time.perf_counter() - t0

def bench_mongo_nested(coll, n=100):
    t0 = time.perf_counter()
    for _ in range(n):
        results = coll.find({"metadata.country": "US"}).limit(50)
        _ = list(results)
    return time.perf_counter() - t0

def bench_pg_jsonb_reads(conn, n=1000):
    cur = conn.cursor()
    ids = [random.randint(0, 99999) for _ in range(n)]
    t0 = time.perf_counter()
    for docid in ids:
        cur.execute("SELECT doc FROM documents WHERE id = %s", (docid,))
        _ = cur.fetchone()
    return time.perf_counter() - t0

def bench_pg_jsonb_gin(conn, n=100):
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT count(*) FROM documents
            WHERE doc @> '{"action": "purchase", "category": "electronics"}'
        """)
        _ = cur.fetchone()[0]
    return time.perf_counter() - t0

def bench_pg_jsonb_nested(conn, n=100):
    """NOW INDEXED: expression index on doc->'metadata'->>'country'"""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT count(*) FROM documents
            WHERE doc->'metadata'->>'country' = 'US'
        """)
        _ = cur.fetchone()[0]
    return time.perf_counter() - t0

# ─── Verification ──────────────────────────────────────────

def verify_index_usage(conn):
    """Check that the nested query uses the expression index, not a seq scan."""
    cur = conn.cursor()
    cur.execute("EXPLAIN SELECT count(*) FROM documents WHERE doc->'metadata'->>'country' = 'US'")
    plan = '\n'.join(row[0] for row in cur.fetchall())
    using_index = 'Index Scan' in plan or 'Bitmap Index Scan' in plan or 'Index Only Scan' in plan
    return using_index, plan

def verify_result_match(mongo_coll, pg_conn):
    """Check that both systems return the same count for the same query."""
    mongo_count = mongo_coll.count_documents({"action": "purchase", "category": "electronics"})
    cur = pg_conn.cursor()
    cur.execute("SELECT count(*) FROM documents WHERE doc @> '{\"action\": \"purchase\", \"category\": \"electronics\"}'")
    pg_count = cur.fetchone()[0]
    return mongo_count == pg_count, mongo_count, pg_count

# ─── Runner ────────────────────────────────────────────────

def run(reads=1000, queries=100):
    mongo_coll = setup_traditional()
    pg = setup_postgres()

    results = {}

    # Verify correctness and index usage
    ok, mc, pc = verify_result_match(mongo_coll, pg)
    if not ok:
        results["verify_error"] = f"Mongo={mc}, PG={pc} — MISMATCH"

    using_index, plan = verify_index_usage(pg)
    results["pg_nested_uses_index"] = str(using_index)
    if not using_index:
        results["pg_nested_explain"] = plan[:200]

    t = bench_mongo_reads(mongo_coll, reads)
    results["mongo_read_by_id"]          = f"{t:.4f}s ({reads} reads)"

    t = bench_mongo_query(mongo_coll, queries)
    results["mongo_indexed_query"]       = f"{t:.4f}s ({queries} queries)"

    t = bench_mongo_nested(mongo_coll, queries)
    results["mongo_nested_query"]        = f"{t:.4f}s ({queries} queries)"

    t = bench_pg_jsonb_reads(pg, reads)
    results["pg_jsonb_read_by_id"]       = f"{t:.4f}s ({reads} reads)"

    t = bench_pg_jsonb_gin(pg, queries)
    results["pg_jsonb_gin_filter"]       = f"{t:.4f}s ({queries} queries)"

    t = bench_pg_jsonb_nested(pg, queries)
    results["pg_jsonb_nested_filter"]    = f"{t:.4f}s ({queries} queries)"

    mongo_coll.database.client.close()
    pg.close()
    return results
