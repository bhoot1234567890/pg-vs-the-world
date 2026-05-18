#!/usr/bin/env python3
"""05 ─ GIS / Spatial: Shapely + R-tree (traditional) vs Postgres native Point + GiST"""
import time, random
import numpy as np
from shapely.geometry import Point, box
from shapely import STRtree
import psycopg2

DB = "dbname=stack_compare user=postgres host=/tmp"

def setup_traditional():
    """Build R-tree spatial index from Shapely."""
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT id, lon, lat FROM locations ORDER BY id")
    rows = cur.fetchall()
    conn.close()

    points = [Point(r[1], r[2]) for r in rows]
    tree = STRtree(points)
    return tree, points, rows

def setup_postgres():
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    cur.execute("CREATE INDEX IF NOT EXISTS idx_locations_point ON locations USING GIST (point)")
    conn.commit()
    return conn

# ─── Benchmarks ────────────────────────────────────────────

def bench_shapely_radius(tree, points, n=200):
    """Find points within radius using STRtree query + manual distance check."""
    cx, cy = -73.9, 40.7  # Manhattan-ish
    search_box = box(cx - 0.05, cy - 0.05, cx + 0.05, cy + 0.05)

    t0 = time.perf_counter()
    for _ in range(n):
        candidates = tree.query(search_box)
        # Manual distance filter
        center = Point(cx, cy)
        _nearby = [idx for idx in candidates if points[idx].distance(center) < 0.05]
    return time.perf_counter() - t0

def bench_pg_radius(conn, n=200):
    """Postgres GiST spatial query: points within radius using native <-> operator."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT id, name FROM locations
            WHERE point <-> point(-73.9, 40.7) < 0.05
            LIMIT 50
        """)
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_pg_bbox(conn, n=200):
    """Postgres GiST: points within bounding box."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT count(*) FROM locations
            WHERE point <@ box(point(-74.0, 40.65), point(-73.8, 40.85))
        """)
        _ = cur.fetchone()
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(queries=200):
    tree, points, rows = setup_traditional()
    pg = setup_postgres()

    results = {}

    t = bench_shapely_radius(tree, points, queries)
    results["shapely_radius_search"] = f"{t:.4f}s ({queries} queries)"

    t = bench_pg_radius(pg, queries)
    results["pg_gist_radius_search"] = f"{t:.4f}s ({queries} queries)"

    t = bench_pg_bbox(pg, queries)
    results["pg_gist_bbox_query"]    = f"{t:.4f}s ({queries} queries)"

    pg.close()
    return results
