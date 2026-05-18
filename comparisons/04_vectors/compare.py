#!/usr/bin/env python3
"""04 ─ Vector Search: ChromaDB (traditional) vs Postgres pgvector + HNSW"""
import time, random, os
import numpy as np
import chromadb
import psycopg2
from pgvector.psycopg2 import register_vector

DB   = "dbname=stack_compare user=postgres host=/tmp"
DIM  = 384
CHROMA_PATH = os.path.join(os.path.dirname(__file__), "chroma_store")

def setup_traditional():
    """Load embeddings into ChromaDB."""
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    collection = client.get_collection("embeddings")

    # Load from PG to build the traditional vector DB (simulates ETL to Pinecone/Chroma)
    conn = psycopg2.connect(DB)
    register_vector(conn)
    cur = conn.cursor()
    cur.execute("SELECT id, text, embedding FROM embeddings ORDER BY id")
    rows = cur.fetchall()
    conn.close()

    # ChromaDB already has data from seed — verify count
    count = collection.count()
    return collection, count

def setup_postgres():
    conn = psycopg2.connect(DB)
    register_vector(conn)
    return conn

# ─── Benchmarks ────────────────────────────────────────────

def bench_chroma_search(collection, n=200, k=10):
    """ChromaDB ANN search (uses HNSW internally)."""
    query = np.random.randn(DIM).astype(np.float32)
    query = query / np.linalg.norm(query)

    t0 = time.perf_counter()
    for _ in range(n):
        results = collection.query(
            query_embeddings=[query.tolist()],
            n_results=k,
        )
    return time.perf_counter() - t0

def bench_chroma_filtered(collection, n=50, k=10):
    """ChromaDB search + metadata filter (hybrid search)."""
    query = np.random.randn(DIM).astype(np.float32)
    query = query / np.linalg.norm(query)

    t0 = time.perf_counter()
    for _ in range(n):
        results = collection.query(
            query_embeddings=[query.tolist()],
            n_results=k,
            where={"id_mod_2": 0},  # Simulate relational filter
        )
    return time.perf_counter() - t0

def bench_pg_vector_search(conn, n=200, k=10):
    """Postgres pgvector HNSW search."""
    cur = conn.cursor()
    vec = np.random.randn(DIM).astype(np.float32)
    vec = vec / np.linalg.norm(vec)

    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT id, embedding <=> %s::vector AS distance
            FROM embeddings
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """, (vec.tolist(), vec.tolist(), k))
        _ = cur.fetchall()
    return time.perf_counter() - t0

def bench_pg_vector_filtered(conn, n=50, k=10):
    """Postgres pgvector + relational filter — hybrid search in one query."""
    cur = conn.cursor()
    vec = np.random.randn(DIM).astype(np.float32)
    vec = vec / np.linalg.norm(vec)

    t0 = time.perf_counter()
    for _ in range(n):
        cur.execute("""
            SELECT id, embedding <=> %s::vector AS distance
            FROM embeddings
            WHERE id %% 2 = 0
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """, (vec.tolist(), vec.tolist(), k))
        _ = cur.fetchall()
    return time.perf_counter() - t0

# ─── Runner ────────────────────────────────────────────────

def run(searches=200, filtered=50):
    collection, count = setup_traditional()
    pg = setup_postgres()

    results = {}

    t = bench_chroma_search(collection, searches)
    results["chromadb_ann_search"]      = f"{t:.4f}s ({searches} searches, {count} vectors)"

    t = bench_chroma_filtered(collection, filtered)
    results["chromadb_hybrid_filtered"] = f"{t:.4f}s ({filtered} hybrid searches)"

    t = bench_pg_vector_search(pg, searches)
    results["pg_vector_hnsw_search"]    = f"{t:.4f}s ({searches} searches)"

    t = bench_pg_vector_filtered(pg, filtered)
    results["pg_vector_hybrid_filtered"] = f"{t:.4f}s ({filtered} hybrid searches)"

    pg.close()
    return results
