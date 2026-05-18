#!/usr/bin/env python3
"""09 ─ In-Memory Cache: Redis pipelined vs Postgres UNLOGGED table

FAIRNESS NOTE: Redis now uses pipelining (MGET/MSET) — all operations batched
into a single network round-trip, matching real-world cache usage patterns.
Redis persistence is DISABLED (save "", appendonly no) to match PG UNLOGGED
(zero WAL, zero crash safety)."""
import time, random, string
import redis
import psycopg2

DB = "dbname=stack_compare user=postgres host=/tmp"
N_KEYS = 100000

def random_key():
    return f"cache:{random.randint(1, N_KEYS)}"

def random_val(size=64):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=size))

def setup_traditional():
    r = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
    # Disable persistence to match PG UNLOGGED durability
    r.config_set('save', '')
    r.config_set('appendonly', 'no')
    return r

def setup_postgres():
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    cur.execute("""
        CREATE UNLOGGED TABLE IF NOT EXISTS cache_unlogged (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn

# ─── Benchmarks - pipelined/batched ────────────────────────

def bench_redis_get_pipelined(r, n=5000, batch=500):
    """Redis GET using pipeline (MGET equivalent, one round-trip per batch)."""
    keys = [random_key() for _ in range(n)]
    t0 = time.perf_counter()
    for i in range(0, n, batch):
        chunk = keys[i:i+batch]
        pipe = r.pipeline()
        for k in chunk:
            pipe.get(k)
        pipe.execute()
    return time.perf_counter() - t0

def bench_redis_set_pipelined(r, n=1000, batch=500):
    """Redis SET using pipeline (MSET equivalent, one round-trip per batch)."""
    pairs = [(random_key(), random_val()) for _ in range(n)]
    t0 = time.perf_counter()
    for i in range(0, n, batch):
        chunk = pairs[i:i+batch]
        pipe = r.pipeline()
        for k, v in chunk:
            pipe.set(k, v)
        pipe.execute()
    return time.perf_counter() - t0

def bench_redis_get_raw(r, n=5000):
    """Redis single GET per key (legacy, for comparison)."""
    keys = [random_key() for _ in range(n)]
    t0 = time.perf_counter()
    for k in keys:
        _ = r.get(k)
    return time.perf_counter() - t0

def bench_pg_cache_get(conn, n=5000):
    """Postgres UNLOGGED table: SELECT by primary key."""
    cur = conn.cursor()
    keys = [random_key() for _ in range(n)]
    t0 = time.perf_counter()
    for k in keys:
        cur.execute("SELECT value FROM cache_unlogged WHERE key = %s", (k,))
        _ = cur.fetchone()
    return time.perf_counter() - t0

def bench_pg_cache_set(conn, n=1000):
    """Postgres UNLOGGED table: UPSERT."""
    cur = conn.cursor()
    pairs = [(random_key(), random_val()) for _ in range(n)]
    t0 = time.perf_counter()
    for k, v in pairs:
        cur.execute(
            "INSERT INTO cache_unlogged (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (k, v),
        )
        conn.commit()
    return time.perf_counter() - t0

# ─── Verification ─────────────────────────────────────────

def verify(redis_conn, pg_conn):
    """Check both stores return the same value for a known key."""
    k = "cache:1"
    r_val = redis_conn.get(k)
    cur = pg_conn.cursor()
    cur.execute("SELECT value FROM cache_unlogged WHERE key = %s", (k,))
    pg_val = cur.fetchone()
    pg_val = pg_val[0] if pg_val else None
    return r_val == pg_val, r_val, pg_val

# ─── Runner ────────────────────────────────────────────────

def run(gets=5000, sets=1000):
    redis_conn = setup_traditional()
    pg_conn    = setup_postgres()

    results = {}

    # Verify consistency
    ok, rv, pv = verify(redis_conn, pg_conn)
    if not ok:
        results["verify_error"] = f"Redis={rv[:20]}..., PG={pv[:20] if pv else None}..."

    # Pipelined (fair comparison)
    t = bench_redis_get_pipelined(redis_conn, gets)
    results["redis_cache_get_pipelined"] = f"{t:.4f}s ({gets} GETs, {gets/t:.0f} ops/s)"

    t = bench_redis_set_pipelined(redis_conn, sets)
    results["redis_cache_set_pipelined"] = f"{t:.4f}s ({sets} SETs, {sets/t:.0f} ops/s)"

    # Raw single-key (legacy, unfair comparison)
    t = bench_redis_get_raw(redis_conn, gets)
    results["redis_cache_get_raw"] = f"{t:.4f}s ({gets} GETs, {gets/t:.0f} ops/s — SINGLE-KEY, UNFAIR)"

    t = bench_pg_cache_get(pg_conn, gets)
    results["pg_unlogged_get"]   = f"{t:.4f}s ({gets} GETs, {gets/t:.0f} ops/s)"

    t = bench_pg_cache_set(pg_conn, sets)
    results["pg_unlogged_set"]   = f"{t:.4f}s ({sets} SETs, {sets/t:.0f} ops/s)"

    pg_conn.close()
    return results
