#!/usr/bin/env python3
"""06 ─ Time-Series: TimescaleDB hypertable (traditional) vs Postgres native partitioning + BRIN"""
import time, random
import psycopg2

DB = "dbname=stack_compare user=postgres host=/tmp"

def setup_traditional():
    """Use TimescaleDB hypertable — already created by seed script."""
    conn = psycopg2.connect(DB)
    return conn

def setup_postgres():
    """Use native partitioned table with BRIN index."""
    conn = psycopg2.connect(DB)
    return conn

# ─── Benchmarks ────────────────────────────────────────────

def bench_timescale_range(conn, n=200):
    """TimescaleDB: time-range with time_bucket aggregation."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT time_bucket('1 hour', ts) AS hour,
                   device_id, metric, avg(value)
            FROM events_tsdb
            WHERE ts >= '2025-06-01' AND ts < '2025-06-02'
            GROUP BY hour, device_id, metric
            ORDER BY hour
        """)
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_timescale_device(conn, n=200):
    """TimescaleDB: filter by device + time range."""
    cur = conn.cursor()
    devices = ["sensor-a", "sensor-b", "gateway-1", "meter-x"]
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT ts, value FROM events_tsdb
            WHERE device_id = %s AND ts >= '2025-03-01' AND ts < '2025-04-01'
            ORDER BY ts LIMIT 100
        """, (random.choice(devices),))
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_pg_range(conn, n=200):
    """Postgres native partitioning + BRIN: time-range aggregation."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT date_trunc('hour', ts) AS hour,
                   device_id, metric, avg(value)
            FROM events
            WHERE ts >= '2025-06-01' AND ts < '2025-06-02'
            GROUP BY hour, device_id, metric
            ORDER BY hour
        """)
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_pg_device(conn, n=200):
    """Postgres native: filter by device + time range."""
    cur = conn.cursor()
    devices = ["sensor-a", "sensor-b", "gateway-1", "meter-x"]
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT ts, value FROM events
            WHERE device_id = %s AND ts >= '2025-03-01' AND ts < '2025-04-01'
            ORDER BY ts LIMIT 100
        """, (random.choice(devices),))
        _ = cur.fetchall()
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(queries=200):
    tsdb = setup_traditional()
    pg   = setup_postgres()

    results = {}

    t = bench_timescale_range(tsdb, queries)
    results["timescaledb_hypertable_range"] = f"{t:.4f}s ({queries} queries)"

    t = bench_timescale_device(tsdb, queries)
    results["timescaledb_device_range"]     = f"{t:.4f}s ({queries} queries)"

    t = bench_pg_range(pg, queries)
    results["pg_partition_brin_range"]      = f"{t:.4f}s ({queries} queries)"

    t = bench_pg_device(pg, queries)
    results["pg_native_device_range"]       = f"{t:.4f}s ({queries} queries)"

    tsdb.close()
    pg.close()
    return results
