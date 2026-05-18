#!/usr/bin/env python3
"""Generate seed data for all 8 comparisons."""
import json, os, random, sqlite3, time, string
from datetime import datetime, timedelta

import numpy as np
import psycopg2
import psycopg2.extras
import redis

DB = "dbname=stack_compare user=postgres host=/tmp"

CATEGORIES = ["electronics", "books", "clothing", "home", "sports"]
PRODUCTS  = ["laptop", "phone", "tablet", "headphones", "monitor", "keyboard", "mouse", "camera"]
DEVICES   = ["sensor-a", "sensor-b", "gateway-1", "meter-x"]
METRICS   = ["temperature", "humidity", "pressure", "voltage"]
LANGUAGES = [
    "The quick brown fox jumps over the lazy dog",
    "PostgreSQL is a powerful open-source database system",
    "Modern software engineering has become a subscription management simulator",
    "Build a highly concurrent wait-free message queue using SKIP LOCKED",
    "Vector databases are unnecessary when you have pgvector extension",
    "Full-text search with trigram fuzzy matching beats Elasticsearch for small apps",
    "Materialized views replace expensive data warehouses like Snowflake",
    "Row-level security lets your database become your entire backend",
    "The dirty little secret the tech industry doesn't want you to know",
    "One battle-tested tool can cannibalize your entire architecture",
]

def db():
    return psycopg2.connect(DB)

def seed_documents(conn, n=10000):
    """Seed JSONB document table."""
    print(f"  Seeding {n} documents ...")
    cur = conn.cursor()
    docs = []
    for i in range(n):
        doc = {
            "user_id":   random.randint(1, 1000),
            "action":    random.choice(["view", "click", "purchase", "share"]),
            "product":   random.choice(PRODUCTS),
            "category":  random.choice(CATEGORIES),
            "price":     round(random.uniform(5, 2000), 2),
            "session":   f"sess_{random.randint(1, 50000)}",
            "metadata":  {"browser": random.choice(["chrome","firefox","safari"]),
                          "country": random.choice(["US","UK","DE","JP","BR"])},
        }
        docs.append((i, psycopg2.extras.Json(doc)))
    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO documents (id, doc) VALUES %s",
        docs,
        template="(%s, %s)",
        page_size=2000,
    )
    conn.commit()

def seed_articles(conn, n=5000):
    """Seed full-text search articles."""
    print(f"  Seeding {n} articles ...")
    cur = conn.cursor()
    titles = [
        "PostgreSQL Performance Guide",
        "Building Scalable Applications",
        "The Decline of Microservices",
        "Why SQL Beats NoSQL",
        "Vector Search in Practice",
        "Full-Text Search Deep Dive",
        "Database Migration Strategies",
        "Caching Strategies That Work",
        "Understanding ACID Transactions",
        "Message Queues Demystified",
    ]
    bodies = LANGUAGES * 500  # repeat to build variety
    rows = []
    for i in range(n):
        title = f"{random.choice(titles)} Part {i}"
        body  = " ".join(random.sample(bodies, random.randint(1, 4)))
        rows.append((title, body))
    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO articles (title, body) VALUES %s",
        rows,
        page_size=2000,
    )
    conn.commit()

def seed_embeddings(conn, n=5000):
    """Seed vector embeddings."""
    print(f"  Seeding {n} embeddings (this uses small random vectors) ...")
    cur = conn.cursor()
    texts = LANGUAGES * 500
    batch = []
    for i in range(n):
        text = random.choice(texts)
        emb = np.random.randn(384).astype(np.float32)
        emb = emb / np.linalg.norm(emb)
        batch.append((text, emb.tolist()))
    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO embeddings (text, embedding) VALUES %s",
        batch,
        template="(%s, %s::vector)",
        page_size=500,
    )
    conn.commit()

def seed_locations(conn, n=5000):
    """Seed spatial locations."""
    print(f"  Seeding {n} locations ...")
    cur = conn.cursor()
    # NYC area: lat 40.5-40.9, lon -74.1 to -73.7
    rows = []
    for i in range(n):
        name = f"place_{i}"
        lat  = 40.5 + random.random() * 0.4
        lon  = -74.1 + random.random() * 0.4
        rows.append((name, lat, lon))
    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO locations (name, lat, lon) VALUES %s",
        rows,
        page_size=2000,
    )
    conn.commit()

def seed_events(conn, n=100000):
    """Seed time-series events."""
    print(f"  Seeding {n} time-series events ...")
    cur = conn.cursor()
    base = datetime(2025, 1, 1)
    batch = []
    for i in range(n):
        ts   = base + timedelta(seconds=random.randint(0, 365*24*3600))
        dev  = random.choice(DEVICES)
        met  = random.choice(METRICS)
        val  = round(random.uniform(0, 100), 2)
        batch.append((ts, dev, met, val))
        if len(batch) >= 5000:
            psycopg2.extras.execute_values(
                cur,
                "INSERT INTO events (ts, device_id, metric, value) VALUES %s",
                batch,
                page_size=1000,
            )
            batch = []
    if batch:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO events (ts, device_id, metric, value) VALUES %s",
            batch,
            page_size=1000,
        )
    conn.commit()

def seed_sales(conn, n=50000):
    """Seed analytics sales data."""
    print(f"  Seeding {n} sales records ...")
    cur = conn.cursor()
    base = datetime(2025, 1, 1)
    batch = []
    for i in range(n):
        sold_at = base + timedelta(seconds=random.randint(0, 365*24*3600))
        prod    = random.choice(PRODUCTS)
        cat     = random.choice(CATEGORIES)
        amt     = round(random.uniform(5, 500), 2)
        qty     = random.randint(1, 10)
        batch.append((prod, cat, amt, qty, sold_at))
        if len(batch) >= 5000:
            psycopg2.extras.execute_values(
                cur,
                "INSERT INTO sales (product, category, amount, quantity, sold_at) VALUES %s",
                batch,
                page_size=1000,
            )
            batch = []
    if batch:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO sales (product, category, amount, quantity, sold_at) VALUES %s",
            batch,
            page_size=1000,
        )
    conn.commit()
    print("  Refreshing materialized view ...")
    cur.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_sales_hourly")
    conn.commit()

def seed_api_users(conn):
    """Seed API users for comparison 8."""
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO api_users (id, username, api_token) VALUES
        (1, 'alice', 'tok_alice_secret'),
        (2, 'bob',   'tok_bob_secret')
        ON CONFLICT DO NOTHING
    """)
    cur.execute("""
        INSERT INTO api_items (id, owner_id, title, body) VALUES
        (1, 1, 'Alice note 1',  'Alice thinks PostgreSQL is amazing'),
        (2, 1, 'Alice note 2',  'Alice benchmarked it herself'),
        (3, 2, 'Bob note 1',    'Bob is still using MongoDB'),
        (4, 2, 'Bob note 2',    'Bob has 3 replicas to maintain')
        ON CONFLICT DO NOTHING
    """)
    conn.commit()

def seed_mongodb(n=10000):
    """Seed MongoDB collection for document store comparison."""
    import pymongo
    print(f"  Seeding {n} documents into MongoDB ...")
    client = pymongo.MongoClient("mongodb://localhost:27017")
    db = client.stack_compare
    coll = db.documents
    coll.drop()
    docs = []
    for i in range(n):
        docs.append({
            "_id": i + 1,
            "user_id":   random.randint(1, 1000),
            "action":    random.choice(["view", "click", "purchase", "share"]),
            "product":   random.choice(PRODUCTS),
            "category":  random.choice(CATEGORIES),
            "price":     round(random.uniform(5, 2000), 2),
            "session":   f"sess_{random.randint(1, 50000)}",
            "metadata":  {"browser": random.choice(["chrome","firefox","safari"]),
                          "country": random.choice(["US","UK","DE","JP","BR"])},
        })
        if len(docs) >= 2000:
            coll.insert_many(docs)
            docs = []
    if docs:
        coll.insert_many(docs)
    # Create indexes
    coll.create_index([("action", 1), ("category", 1)])
    coll.create_index([("metadata.country", 1)])
    client.close()
def seed_sqlite_timeseries(n=100000):
    """Create SQLite time-series DB for traditional comparison."""
    import sqlite3
    path = os.path.expanduser("~/development/db testing/comparisons/06_timeseries/timeseries.db")
    print(f"  Seeding {n} events into SQLite ...")
    con = sqlite3.connect(path)
    con.execute("DROP TABLE IF EXISTS events")
    con.execute("""
        CREATE TABLE events (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            ts        TEXT NOT NULL,
            device_id TEXT NOT NULL,
            metric    TEXT NOT NULL,
            value     REAL NOT NULL
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_events_device ON events(device_id, ts)")
    base = datetime(2025, 1, 1)
    batch = []
    for i in range(n):
        ts   = (base + timedelta(seconds=random.randint(0, 365*24*3600))).isoformat()
        dev  = random.choice(DEVICES)
        met  = random.choice(METRICS)
        val  = round(random.uniform(0, 100), 2)
        batch.append((ts, dev, met, val))
        if len(batch) >= 5000:
            con.executemany("INSERT INTO events (ts, device_id, metric, value) VALUES (?,?,?,?)", batch)
            batch = []
    if batch:
        con.executemany("INSERT INTO events (ts, device_id, metric, value) VALUES (?,?,?,?)", batch)
    con.commit()
    con.close()

def seed_elasticsearch(n=5000):
    """Seed Elasticsearch index for full-text search comparison."""
    from elasticsearch import Elasticsearch, helpers
    print(f"  Seeding {n} docs into Elasticsearch ...")
    es = Elasticsearch("http://localhost:9200")
    if es.indices.exists(index="articles"):
        es.indices.delete(index="articles")
    es.indices.create(index="articles", body={
        "settings": {"number_of_shards": 1, "number_of_replicas": 0},
        "mappings": {
            "properties": {
                "title": {"type": "text"},
                "body":  {"type": "text"},
            }
        }
    })
    titles = [
        "PostgreSQL Performance Guide",
        "Building Scalable Applications",
        "The Decline of Microservices",
    ]
    bodies = LANGUAGES * 500
    actions = []
    for i in range(n):
        title = f"{random.choice(titles)} Part {i}"
        body  = " ".join(random.sample(bodies, random.randint(1, 4)))
        actions.append({"_index": "articles", "_source": {"title": title, "body": body}})
        if len(actions) >= 1000:
            helpers.bulk(es, actions)
            actions = []
    if actions:
        helpers.bulk(es, actions)
    es.indices.refresh(index="articles")
    print(f"  Seeded {n} docs into Elasticsearch")
def seed_cache_data():
    """Seed 100K keys into Redis and PG unlogged table for cache comparison.
    Disables Redis persistence to match PG UNLOGGED durability."""
    import string
    print("  Seeding 100000 cache keys into Redis (persistence OFF) and PG unlogged table ...")
    r = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
    r.config_set('save', '')
    r.config_set('appendonly', 'no')
    print("  Redis persistence disabled for fair UNLOGGED comparison")
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    cur.execute("TRUNCATE cache_unlogged")
    batch_pg = []
    for i in range(100000):
        key = f"cache:{i+1}"
        val = ''.join(random.choices(string.ascii_letters + string.digits, k=64))
        r.set(key, val)
        batch_pg.append((key, val))
        if len(batch_pg) >= 5000:
            psycopg2.extras.execute_values(cur, "INSERT INTO cache_unlogged (key, value) VALUES %s", batch_pg)
            batch_pg = []
    if batch_pg:
        psycopg2.extras.execute_values(cur, "INSERT INTO cache_unlogged (key, value) VALUES %s", batch_pg)
    conn.commit()
    conn.close()
    r.close()
    print("  Seeded 100000 cache keys")
def seed_timescaledb(n=100000):
    """Seed TimescaleDB hypertable for time-series comparison."""
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    print(f"  Seeding {n} rows into TimescaleDB hypertable ...")
    cur.execute("DROP TABLE IF EXISTS events_tsdb CASCADE")
    cur.execute("""
        CREATE TABLE events_tsdb (
            ts         TIMESTAMPTZ NOT NULL,
            device_id  TEXT NOT NULL,
            metric     TEXT NOT NULL,
            value      DOUBLE PRECISION NOT NULL
        )
    """)
    cur.execute("SELECT create_hypertable('events_tsdb', 'ts')")
    cur.execute("CREATE INDEX ON events_tsdb (device_id, ts DESC)")
    base = datetime(2025, 1, 1)
    batch = []
    for i in range(n):
        ts   = base + timedelta(seconds=random.randint(0, 365*24*3600))
        dev  = random.choice(DEVICES)
        met  = random.choice(METRICS)
        val  = round(random.uniform(0, 100), 2)
        batch.append((ts, dev, met, val))
        if len(batch) >= 5000:
            psycopg2.extras.execute_values(
                cur, "INSERT INTO events_tsdb (ts, device_id, metric, value) VALUES %s",
                batch, page_size=1000)
            batch = []
    if batch:
        psycopg2.extras.execute_values(
            cur, "INSERT INTO events_tsdb (ts, device_id, metric, value) VALUES %s",
            batch, page_size=1000)
    conn.commit()
    conn.close()
    print(f"  Seeded {n} rows into TimescaleDB hypertable")
def seed_chromadb(n=5000):
    """Create ChromaDB collection for vector search comparison."""
    import chromadb
    import shutil
    path = os.path.expanduser("~/development/db testing/comparisons/04_vectors/chroma_store")
    print(f"  Seeding {n} vectors into ChromaDB ...")
    if os.path.exists(path):
        shutil.rmtree(path)
    client = chromadb.PersistentClient(path=path)
    collection = client.create_collection(
        name="embeddings",
        metadata={"hnsw:space": "cosine"},
    )
    texts = LANGUAGES * 500
    ids = [str(i) for i in range(n)]
    documents = [random.choice(texts) for _ in range(n)]
    embeddings = []
    for _ in range(n):
        emb = np.random.randn(384).astype(np.float32)
        emb = emb / np.linalg.norm(emb)
        embeddings.append(emb.tolist())
    metadatas = [{"id_mod_2": i % 2} for i in range(n)]
    # Batch insert in chunks (ChromaDB has limits)
    chunk = 500
    for i in range(0, n, chunk):
        collection.add(
            ids=ids[i:i+chunk],
            documents=documents[i:i+chunk],
            embeddings=embeddings[i:i+chunk],
            metadatas=metadatas[i:i+chunk],
        )
    print(f"  Seeded {n} vectors into ChromaDB")
if __name__ == "__main__":
    print("=== Seeding PostgreSQL ===")
    conn = db()
    cur = conn.cursor()
    cur.execute(open(os.path.expanduser("~/development/db testing/setup_schema.sql")).read())
    conn.commit()

    seed_documents(conn, 100000)
    seed_articles(conn, 50000)
    seed_embeddings(conn, 50000)
    seed_locations(conn, 50000)
    seed_events(conn, 1000000)
    seed_sales(conn, 500000)
    seed_api_users(conn)
    conn.close()

    print("\n=== Seeding Traditional Alternatives (10x) ===")
    seed_mongodb(100000)
    seed_timescaledb(1000000)
    seed_elasticsearch(50000)
    seed_chromadb(50000)
    seed_cache_data()

    print("\n✅ All seed data generated.")
