#!/usr/bin/env python3
"""10 ─ Auth: Python bcrypt (traditional) vs Postgres pgcrypto"""
import time, random, string
import bcrypt
import psycopg2

DB = "dbname=stack_compare user=postgres host=/tmp"
PASSWORD = "correct-horse-battery-staple-2025!"

def setup_traditional():
    """Pre-compute a bcrypt hash in Python."""
    # Hash once for warmup
    hashed = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=10))
    return hashed

def setup_postgres():
    """Enable pgcrypto and generate a hash."""
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    cur.execute("SELECT crypt(%s, gen_salt('bf', 10))", (PASSWORD,))
    hashed = cur.fetchone()[0]
    conn.commit()
    return conn, hashed

# ─── Benchmarks ────────────────────────────────────────────

def bench_bcrypt_verify(hashed, n=500):
    """Python bcrypt.checkpw."""
    t0 = time.perf_counter()
    for _ in range(n):
        bcrypt.checkpw(PASSWORD.encode(), hashed)
    return time.perf_counter() - t0

def bench_bcrypt_wrong(hashed, n=500):
    """Python bcrypt.checkpw with wrong password."""
    t0 = time.perf_counter()
    for _ in range(n):
        bcrypt.checkpw(b"wrong-password-12345", hashed)
    return time.perf_counter() - t0

def bench_pg_crypt_verify(conn, hashed, n=500):
    """Postgres pgcrypto: SELECT crypt(password, hash) = hash."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("SELECT crypt(%s, %s) = %s", (PASSWORD, hashed, hashed))
        _ = cur.fetchone()[0]
    return time.perf_counter() - t0

def bench_pg_crypt_wrong(conn, hashed, n=500):
    """Postgres pgcrypto with wrong password."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("SELECT crypt(%s, %s) = %s", ("wrong-password-12345", hashed, hashed))
        _ = cur.fetchone()[0]
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(verifies=500):
    py_hash = setup_traditional()
    pg_conn, pg_hash = setup_postgres()

    results = {}

    t = bench_bcrypt_verify(py_hash, verifies)
    results["bcrypt_verify"]   = f"{t:.4f}s ({verifies} verifications, {verifies/t:.0f} ops/s)"

    t = bench_bcrypt_wrong(py_hash, verifies)
    results["bcrypt_wrong"]    = f"{t:.4f}s ({verifies} rejections, {verifies/t:.0f} ops/s)"

    t = bench_pg_crypt_verify(pg_conn, pg_hash, verifies)
    results["pgcrypto_verify"] = f"{t:.4f}s ({verifies} verifications, {verifies/t:.0f} ops/s)"

    t = bench_pg_crypt_wrong(pg_conn, pg_hash, verifies)
    results["pgcrypto_wrong"]  = f"{t:.4f}s ({verifies} rejections, {verifies/t:.0f} ops/s)"

    pg_conn.close()
    return results
