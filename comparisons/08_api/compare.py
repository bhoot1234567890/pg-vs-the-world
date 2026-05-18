#!/usr/bin/env python3
"""08 ─ API: Traditional REST server vs Direct SQL with Row-Level Security"""
import time, json, subprocess, os, uuid, urllib.request
import psycopg2

DB  = "dbname=stack_compare user=postgres host=/tmp"
API_PORT = 3099
SERVER_DIR = os.path.dirname(__file__)
SERVER_JS  = os.path.join(SERVER_DIR, "server.js")

_server_process = None

def setup_traditional():
    """Launch Express API server."""
    global _server_process
    env = os.environ.copy()
    env["PORT"] = str(API_PORT)
    env["PGDATABASE"] = "stack_compare"
    env["PGUSER"] = "postgres"
    env["PGHOST"] = "/tmp"
    if _server_process is None:
        _server_process = subprocess.Popen(
            ["node", SERVER_JS],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://localhost:{API_PORT}/health", timeout=1)
                break
            except Exception:
                time.sleep(0.2)
    return f"http://localhost:{API_PORT}"

def setup_postgres():
    return psycopg2.connect(DB)

def teardown_traditional():
    global _server_process
    if _server_process:
        _server_process.terminate()
        _server_process.wait(timeout=5)
        _server_process = None

# ─── Benchmarks ────────────────────────────────────────────

def bench_rest_api(base_url, n=200):
    """Call REST API to get user's items."""
    t0 = time.perf_counter()
    for _ in range(n):
        req = urllib.request.Request(
            f"{base_url}/items",
            headers={"Authorization": "Bearer tok_alice_secret"},
        )
        resp = urllib.request.urlopen(req)
        _ = json.loads(resp.read())
    return time.perf_counter() - t0

def bench_rest_api_create(base_url, n=100):
    """Call REST API to create items (unique prefix per run avoids collisions)."""
    prefix = uuid.uuid4().hex[:8]
    t0 = time.perf_counter()
    for i in range(n):
        data = json.dumps({"title": f"api_{prefix}_{i}", "body": "benchmark"}).encode()
        req = urllib.request.Request(
            f"{base_url}/items",
            data=data,
            headers={
                "Authorization": "Bearer tok_alice_secret",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        resp = urllib.request.urlopen(req)
        _ = json.loads(resp.read())
    return time.perf_counter() - t0

def bench_direct_sql_read(conn, n=200):
    """Direct SQL with row-level security."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("SET LOCAL app.current_user_id = '1'")
        cur.execute("SELECT id, title, body FROM api_items")
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_direct_sql_create(conn, n=100):
    """Direct SQL insert with RLS (unique prefix avoids collisions)."""
    cur = conn.cursor()
    prefix = f"sql_{uuid.uuid4().hex[:8]}"
    t0 = time.perf_counter()
    for i in range(n):
        cur.execute("SET LOCAL app.current_user_id = '1'")
        cur.execute(
            "INSERT INTO api_items (owner_id, title, body) VALUES (1, %s, %s)",
            (f"{prefix}_{i}", "benchmark"),
        )
        conn.commit()
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(reads=200, writes=100):
    results = {}

    try:
        base = setup_traditional()
        t = bench_rest_api(base, reads)
        results["express_rest_read"]   = f"{t:.4f}s ({reads} HTTP GETs)"
        t = bench_rest_api_create(base, writes)
        results["express_rest_create"] = f"{t:.4f}s ({writes} HTTP POSTs)"
    except Exception as e:
        results["express_rest_read"]   = f"ERROR: {e}"
        results["express_rest_create"] = f"ERROR: {e}"

    pg = setup_postgres()
    t = bench_direct_sql_read(pg, reads)
    results["pg_rls_direct_read"]     = f"{t:.4f}s ({reads} RLS SELECTs)"
    t = bench_direct_sql_create(pg, writes)
    results["pg_rls_direct_create"]   = f"{t:.4f}s ({writes} RLS INSERTs)"
    pg.close()

    return results
