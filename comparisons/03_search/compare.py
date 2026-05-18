#!/usr/bin/env python3
"""03 ─ Full-Text Search: Elasticsearch (traditional) vs Postgres TSVector/pg_trgm"""
import time, random
from elasticsearch import Elasticsearch
import psycopg2

DB = "dbname=stack_compare user=postgres host=/tmp"
ES_URL = "http://localhost:9200"

def setup_traditional():
    es = Elasticsearch(ES_URL)
    # Verify index exists
    if not es.indices.exists(index="articles"):
        raise RuntimeError("Elasticsearch index 'articles' not found — run setup_seed.py first")
    return es

def setup_postgres():
    return psycopg2.connect(DB)

# ─── Benchmarks ────────────────────────────────────────────

def bench_es_search(es, n=200):
    """Elasticsearch full-text search."""
    queries = [
        "database system",
        "message queue",
        "skip locked",
        "vector search",
        "full text",
    ]
    t0 = time.perf_counter()
    for _ in range(n):
        results = es.search(index="articles", body={
            "query": {
                "match": {
                    "body": random.choice(queries)
                }
            },
            "size": 20
        })
    return time.perf_counter() - t0

def bench_es_fuzzy(es, n=100):
    """Elasticsearch fuzzy search (typo-tolerant)."""
    queries = ["databse", "postgreSQ", "queu", "vektor", "search"]
    t0 = time.perf_counter()
    for _ in range(n):
        results = es.search(index="articles", body={
            "query": {
                "match": {
                    "title": {
                        "query": random.choice(queries),
                        "fuzziness": "AUTO"
                    }
                }
            },
            "size": 20
        })
    return time.perf_counter() - t0

def bench_pg_tsvector(conn, n=200):
    """Postgres TSVector full-text search."""
    cur = conn.cursor()
    queries = [
        "database system",
        "message queue",
        "skip locked",
        "vector",
        "full-text search",
    ]
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT ts_rank(search_vec, query) AS rank, title
            FROM articles, plainto_tsquery('english', %s) query
            WHERE search_vec @@ query
            ORDER BY rank DESC LIMIT 20
        """, (random.choice(queries),))
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_pg_trigram(conn, n=100):
    """Postgres pg_trgm fuzzy / typo-tolerant search."""
    cur = conn.cursor()
    typos = ["databse", "PostgreSQ", "queu", "vektor", "serch"]
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT title, similarity(title, %s) AS sml
            FROM articles
            WHERE title %% %s
            ORDER BY sml DESC LIMIT 20
        """, (random.choice(typos), random.choice(typos)))
        _ = cur.fetchall()
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(searches=200, typos=100):
    es = setup_traditional()
    pg = setup_postgres()

    results = {}

    t = bench_es_search(es, searches)
    results["elasticsearch_match"]       = f"{t:.4f}s ({searches} searches)"

    t = bench_es_fuzzy(es, typos)
    results["elasticsearch_fuzzy"]       = f"{t:.4f}s ({typos} fuzzy searches)"

    t = bench_pg_tsvector(pg, searches)
    results["pg_tsvector_search"]        = f"{t:.4f}s ({searches} searches)"

    t = bench_pg_trigram(pg, typos)
    results["pg_trgm_fuzzy"]             = f"{t:.4f}s ({typos} fuzzy searches)"

    pg.close()
    return results
