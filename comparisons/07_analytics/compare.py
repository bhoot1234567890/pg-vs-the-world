#!/usr/bin/env python3
"""07 ─ Analytics: pandas in-memory (traditional) vs Postgres Materialized Views"""
import time
import pandas as pd
import psycopg2
from sqlalchemy import create_engine
DB = "dbname=stack_compare user=postgres host=/tmp"

def setup_traditional():
    """Load sales data into a pandas DataFrame."""
    engine = create_engine("postgresql://postgres@/stack_compare?host=/tmp")
    df = pd.read_sql("SELECT product, category, amount, quantity, sold_at FROM sales", engine)
    df['sold_at'] = pd.to_datetime(df['sold_at'])
    engine.dispose()
    return df

def setup_postgres():
    conn = psycopg2.connect(DB)
    return conn

# ─── Benchmarks ────────────────────────────────────────────

def bench_pandas_aggregate(df, n=50):
    """Pandas: group by hour + product + category."""
    df = df.copy()
    t0 = time.perf_counter()
    for _ in range(n):
        result = (
            df.groupby([
                pd.Grouper(key='sold_at', freq='1h'),
                'product',
                'category'
            ])
            .agg(total_revenue=('amount', 'sum'),
                 total_units=('quantity', 'sum'),
                 order_count=('amount', 'count'))
            .reset_index()
        )
    return time.perf_counter() - t0

def bench_pandas_filtered(df, n=100):
    """Pandas: filter by date range + aggregate."""
    df = df.copy()
    t0 = time.perf_counter()
    for _ in range(n):
        mask = (df['sold_at'] >= '2025-03-01') & (df['sold_at'] < '2025-04-01')
        filtered = df[mask]
        result = (
            filtered.groupby('category')
            .agg(total_revenue=('amount', 'sum'))
            .reset_index()
        )
    return time.perf_counter() - t0

def bench_pg_materialized(conn, n=50):
    """Postgres: query pre-built materialized view (no recomputation)."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT hour, product, category, total_revenue, total_units, order_count
            FROM mv_sales_hourly
            ORDER BY hour, product, category
        """)
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_pg_mv_filtered(conn, n=100):
    """Postgres: query materialized view with date filter."""
    cur = conn.cursor()
    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT category, sum(total_revenue) as total
            FROM mv_sales_hourly
            WHERE hour >= '2025-03-01' AND hour < '2025-04-01'
            GROUP BY category
        """)
        _ = cur.fetchall()
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(aggregations=50, filtered=100):
    df = setup_traditional()
    pg = setup_postgres()

    results = {}

    t = bench_pandas_aggregate(df, aggregations)
    results["pandas_groupby_aggregate"] = f"{t:.4f}s ({aggregations} full aggregations)"

    t = bench_pandas_filtered(df, filtered)
    results["pandas_filtered_aggregate"] = f"{t:.4f}s ({filtered} filtered queries)"

    t = bench_pg_materialized(pg, aggregations)
    results["pg_materialized_view"] = f"{t:.4f}s ({aggregations} queries on pre-built MV)"

    t = bench_pg_mv_filtered(pg, filtered)
    results["pg_mv_filtered"] = f"{t:.4f}s ({filtered} filtered MV queries)"

    pg.close()
    return results
