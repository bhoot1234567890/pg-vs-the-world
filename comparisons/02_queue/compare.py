#!/usr/bin/env python3
"""02 ─ Job Queue: Redis (traditional) vs Postgres SKIP LOCKED"""
import time, random, json, threading
import redis
import psycopg2
import psycopg2.extras

DB = "dbname=stack_compare user=postgres host=/tmp"

def setup_traditional():
    r = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
    # Clear and seed
    r.delete("jobs:pending")
    for i in range(5000):
        r.lpush("jobs:pending", json.dumps({"job_id": i, "task": f"process_{i}", "data": random.random()}))
    return r

def setup_postgres():
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    cur.execute("DELETE FROM job_queue")
    rows = [(json.dumps({"task": f"process_{i}", "data": random.random()}),)
            for i in range(5000)]
    psycopg2.extras.execute_values(
        cur, "INSERT INTO job_queue (payload) VALUES %s", rows, page_size=2000)
    conn.commit()
    return conn

# ─── Benchmarks ────────────────────────────────────────────

def bench_redis_dequeue(r, n=500, workers=4):
    """RPOP (no blocking needed for benchmark)."""
    results = []
    lock = threading.Lock()

    def worker():
        local = 0
        for _ in range(n // workers):
            job = r.rpop("jobs:pending")
            if job:
                _parsed = json.loads(job)
                local += 1
        with lock:
            results.append(local)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    elapsed = time.perf_counter() - t0
    return elapsed, sum(results)

def bench_pg_dequeue(conn, n=500, workers=4):
    """SELECT ... FOR UPDATE SKIP LOCKED."""
    results = []
    lock = threading.Lock()

    def worker():
        local = 0
        wconn = psycopg2.connect(DB)
        wcur = wconn.cursor()
        for _ in range(n // workers):
            wcur.execute("""
                DELETE FROM job_queue
                WHERE id = (
                    SELECT id FROM job_queue
                    WHERE status = 'pending'
                    ORDER BY created_at
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING id
            """)
            row = wcur.fetchone()
            if row:
                wconn.commit()
                local += 1
        wconn.close()
        with lock:
            results.append(local)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    elapsed = time.perf_counter() - t0
    return elapsed, sum(results)

# ─── Runner ────────────────────────────────────────────────

def run(jobs=500, workers=4):
    redis_conn = setup_traditional()
    pg_conn    = setup_postgres()

    results = {}

    t, count = bench_redis_dequeue(redis_conn, jobs, workers)
    results["redis_rpop_dequeue"]  = f"{t:.4f}s ({count} jobs, {workers} workers)"

    t, count = bench_pg_dequeue(pg_conn, jobs, workers)
    results["pg_skip_locked_queue"] = f"{t:.4f}s ({count} jobs, {workers} workers)"

    pg_conn.close()
    return results
