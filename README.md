# pg-vs-the-world

![platform](https://img.shields.io/badge/platform-macOS%20(Apple%20Silicon)-blue)
![python](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![postgresql](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)
![mongodb](https://img.shields.io/badge/MongoDB-8-47A248?logo=mongodb&logoColor=white)
![elasticsearch](https://img.shields.io/badge/Elasticsearch-7.17-005571?logo=elasticsearch&logoColor=white)
![redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)
![status](https://img.shields.io/badge/type-benchmark%20suite-orange)

**Can one database — PostgreSQL — replace your entire stack?** This is *Stack Cannibalizer*, a benchmark suite that runs identical workloads against PostgreSQL and the specialist tool each workload is famous for, then measures who actually wins.

It compares PostgreSQL 16 (with `pgvector`, `pg_trgm`, `timescaledb`, `pgcrypto`) against **MongoDB, Redis, Elasticsearch, ChromaDB, TimescaleDB, Pandas, an Express API server, Shapely, and Python bcrypt** across 10 workload categories. Every claim below comes from a real run captured in [`BENCHMARK_RESULTS.md`](./BENCHMARK_RESULTS.md) — generated 2026-05-17 on an Apple M1 Max (64 GB RAM, NVMe) against a 688 MB dataset at 10× scale.

> **Headline scorecard:** PostgreSQL wins 7 categories, the traditional tool wins 8, and 3 are statistical ties. Postgres is *not* a universal replacement — but it dominates spatial (34×), vector-plus-filter (25×), and direct-SQL API paths (6.8–17×).

---

## ✨ Features

- **10 head-to-head comparisons**, each pitting a specialist database/service against the equivalent PostgreSQL feature (JSONB, `SKIP LOCKED`, `TSVECTOR`, `pgvector`, `GiST`/`Point`, `BRIN` partitioning, materialized views, row-level security, `UNLOGGED` tables, `pgcrypto`).
- **Honest cold/hot methodology** — 11 iterations per module (1 cold + 10 warm), with the first 2 warm runs discarded as settling. Hot results report **median ± IQR/2 with CV%**, not "best of N", so outliers can't masquerade as wins.
- **Verification, not just timing** — index usage is checked via `EXPLAIN`, and result counts are cross-validated between the two stacks.
- **Fairness fixes built in** — Redis is benchmarked with pipelined batches (the way it's used in production), JSONB queries hit a real expression index, and Redis persistence is disabled to match `UNLOGGED` durability.
- **Uniform module interface** — every `comparisons/NN_*/compare.py` exports `run() → dict[str, str]`, so the master runner treats them identically and you can run any one standalone.
- **Human- and machine-readable output** — colored terminal tables, plus [`benchmark_results.json`](./benchmark_results.json) for downstream tooling.

---

## 📦 Installation

**Prerequisites** — macOS on Apple Silicon. The suite assumes globally-installed services (no virtualenv, no container). PostgreSQL must listen on the `/tmp` Unix socket as user `postgres`; the other services use their default localhost ports.

| Dependency | Version / Notes |
|---|---|
| PostgreSQL | 16 (Homebrew) + extensions: `pgvector` 0.8.2, `pg_trgm` 1.6, `timescaledb` 2.28, `pgcrypto` 1.3 |
| MongoDB | Community 8 |
| Elasticsearch | 7.17.4 on JDK 17 (`xpack.ml.enabled=false`) |
| Redis | 7 (default port) |
| ChromaDB | embedded Python library (persistent on-disk mode) |
| Python | 3.13 |
| Node.js | 24 (only for the `08_api` Express server) |

**One-shot setup** installs every service, compiles `pgvector` + `timescaledb` from source, creates the `stack_compare` database, and seeds 10×-scale data:

```bash
# macOS, Apple Silicon — run once
./setup.sh
```

To provision manually instead:

```bash
# Python dependencies (global site-packages)
pip3 install -r requirements.txt

# Node dependencies for the API comparison
cd comparisons/08_api && npm install

# Create the database + schema (tables, extensions, indexes, partitions, RLS)
createdb -U postgres stack_compare
psql -U postgres -d stack_compare -f setup_schema.sql

# Seed all 10 workloads at 10× scale (~5 min)
python3 setup_seed.py
```

---

## 🚀 Usage

Run the full suite (10 comparisons × 11 iterations, cold + hot, ~10 min):

```bash
KMP_DUPLICATE_LIB_OK=TRUE python3 benchmark.py
```

Run a single comparison module on its own:

```bash
python3 -c "import importlib; print(importlib.import_module('comparisons.02_queue.compare').run())"
```

Re-seed everything (repopulates all services at 10× scale):

```bash
python3 setup_seed.py
```

Reset PostgreSQL from scratch and reseed:

```bash
psql -U postgres -d stack_compare -f setup_schema.sql
python3 setup_seed.py
```

Sanity-check that the services are alive:

```bash
pg_isready
mongosh --eval "db.ping()"
redis-cli ping
curl -s http://localhost:9200/
```

### What it measures

Each module times identical workloads on both stacks with `time.perf_counter()` and returns strings like `"0.0720s (1000 reads)"`. The runner parses those into milliseconds and computes:

- **Cold** — the first run after module import (no explicit cache purge).
- **Hot** — the **median of iterations 4–11** (2 settling warm runs are discarded), reported as `median ± IQR/2` with a CV% flag when variation exceeds 5%.
- **Speedup** — cold→hot ratio, printed only when it exceeds 1.15× to filter out noise.

Datasets at 10× scale: 100 K documents, 50 K articles, 50 K vectors, 50 K locations, **1 M time-series events**, 500 K sales rows, 100 K cache keys — 688 MB total across all stores.

---

## 🧱 Architecture

```
benchmark.py                              ← master runner
  → importlib.import_module() per comparison module
  → 11 iterations (1 cold + 10 warm, discard first 2 warm)
  → parse "Ns (M reads)" → min/max/median/IQR → colored tables
  → writes benchmark_results.json

setup_seed.py                             ← one-shot 10× data population
  → setup_schema.sql (PG tables, 4 extensions, indexes, 24 partitions, RLS)
  → 13 seed functions across PG, MongoDB, ES, ChromaDB, TimescaleDB, Redis

comparisons/NN_category/compare.py        ← 10 modules, uniform interface
  → setup_traditional()  # connect to external service
  → setup_postgres()     # connect to PG via /tmp socket
  → bench_*()            # raw benchmarks, return seconds
  → run(**kwargs) → dict[str, str]   # public entry point
```

**Key invariant:** every comparison module exports `run() → dict[str, str]`. Traditional keys never start with `pg_`; PostgreSQL keys always do. The runner groups keys by that prefix to print the two columns side by side.

```mermaid
flowchart LR
    subgraph PG["PostgreSQL 16 (stack_compare)"]
        direction TB
        PG1["JSONB + GIN"]
        PG2["SKIP LOCKED"]
        PG3["TSVector + pg_trgm"]
        PG4["pgvector + HNSW"]
        PG5["Point + GiST"]
        PG6["Partitioning + BRIN"]
        PG7["Materialized View"]
        PG8["Direct SQL + RLS"]
        PG9["UNLOGGED table"]
        PG10["pgcrypto"]
    end
    subgraph TRAD["Specialist tools"]
        direction TB
        T1["MongoDB"]
        T2["Redis"]
        T3["Elasticsearch"]
        T4["ChromaDB"]
        T5["Shapely"]
        T6["TimescaleDB"]
        T7["Pandas"]
        T8["Express HTTP"]
        T9["Redis (cache)"]
        T10["Python bcrypt"]
    end
    RUN["benchmark.py<br/>11 iterations · cold/hot"] --> PG
    RUN --> TRAD
    PG -- median ± IQR --> OUT["BENCHMARK_RESULTS.md<br/>benchmark_results.json"]
    TRAD -- median ± IQR --> OUT
```

| Directory | Comparison |
|---|---|
| `comparisons/01_documents/` | MongoDB vs PG JSONB — reads, GIN queries, nested filters |
| `comparisons/02_queue/` | Redis RPOP vs PG `SELECT ... FOR UPDATE SKIP LOCKED` |
| `comparisons/03_search/` | Elasticsearch vs PG `TSVECTOR` + `pg_trgm` |
| `comparisons/04_vectors/` | ChromaDB vs `pgvector` + HNSW (ANN + hybrid) |
| `comparisons/05_gis/` | Shapely `STRtree` vs PG native `Point` + `GiST` |
| `comparisons/06_timeseries/` | TimescaleDB hypertable vs PG partitioning + BRIN |
| `comparisons/07_analytics/` | Pandas vs PG materialized views |
| `comparisons/08_api/` | Express REST vs direct SQL + row-level security |
| `comparisons/09_cache/` | Redis GET/SET vs PG `UNLOGGED` table |
| `comparisons/10_auth/` | Python bcrypt vs PG `pgcrypto` |

---

## 📊 Results (real, from the 2026-05-17 run)

Full numbers live in [`BENCHMARK_RESULTS.md`](./BENCHMARK_RESULTS.md). Highlights — cold→hot median, with the winner's multiplier:

| Category | Test | Traditional | PostgreSQL | Winner |
|---|---|---|---|---|
| Documents | Read 1 K by ID | Mongo 277 ms | PG **72 ms** | **PG 3.8×** |
| Documents | Query 100 (indexed) | Mongo **30 ms** | PG 456 ms | **Mongo 15×** |
| Queue | Dequeue 500 (4 workers) | Redis **25 ms** | PG 62 ms | **Redis 2.5×** |
| Search | Search 200 | ES **331 ms** | PG 1,702 ms | **ES 5.1×** |
| Search | Fuzzy 100 | ES **103 ms** | PG 1,381 ms | **ES 13.4×** |
| Vectors | ANN 200 (50 K) | Chroma **502 ms** | PG 898 ms | **Chroma 1.8×** |
| Vectors | Hybrid (vector+filter) 50 | Chroma 5,351 ms | PG **217 ms** | **PG 25×** 🔥 |
| GIS | Radius search 200 | Shapely 1,497 ms | PG **44 ms** | **PG 34×** |
| Time-series | Range agg 200 | Timescale **358 ms** | PG 1,160 ms | **Timescale 3.2×** |
| Time-series | Device+time 200 | Timescale 56 ms | PG **31 ms** | **PG 1.8×** |
| Analytics | Full agg 50 | Pandas 15.8 s | PG 20.0 s | **Tie** (IQR overlap) |
| API | Read 200 items | Express 6,190 ms | PG **908 ms** | **PG 6.8×** |
| API | Create 100 items | Express 329 ms | PG **19 ms** | **PG 17×** |
| Cache | GET 5 K (batched) | Redis **42 ms** | PG 221 ms | **Redis 5.3×** |
| Cache | SET 1 K (batched) | Redis **11 ms** | PG 75 ms | **Redis 6.8×** |
| Auth | Verify 500 (cost 10) | bcrypt 30.3 s | pgcrypto 31.6 s | **Tie** |

**Takeaways**

- PostgreSQL is the right tool for **spatial radius search, hybrid vector + relational filters, and direct-SQL-with-RLS access patterns** — the relational engine does in one indexed query what the specialists do in two phases or in Python.
- The specialists still win decisively at **their core job**: Redis pipelined cache (5–7×), Elasticsearch fuzzy search (13×), MongoDB indexed document queries (10–15×), and TimescaleDB range aggregates (3.2×).
- **Auth is a wash** — both use bcrypt at cost factor 10, and the ~1.5 ms SQL round-trip is lost in 58 ms-per-hash compute.

---

## ⚙️ Configuration

There are no environment variables or CLI flags — all endpoints are hardcoded by convention:

| Setting | Value |
|---|---|
| PostgreSQL | `dbname=stack_compare user=postgres host=/tmp` (Unix socket) |
| MongoDB | `mongodb://localhost:27017`, db `stack_compare` |
| Elasticsearch | `http://localhost:9200`, index `articles` |
| Redis | `localhost:6379`, db 0 |
| Iterations | 11 (1 cold + 10 warm; first 2 warm discarded) |
| Scale | 10× (`setup_seed.py`), 688 MB total |

The PostgreSQL schema, extensions, indexes, partitions, and row-level-security policies all live in [`setup_schema.sql`](./setup_schema.sql). Connection pooling is deliberately omitted — each benchmark opens a fresh `psycopg2.connect()` per run.

---

## 🤝 Contributing

There is no formal test framework — **the benchmark run is the test**. To add a new comparison:

1. Create `comparisons/NN_name/compare.py` implementing the standard interface: `setup_traditional()`, `setup_postgres()`, `bench_*()` helpers, and a `run(**kwargs) → dict[str, str]` entry point. Traditional keys must not start with `pg_`; PG keys must.
2. Register it in the `COMPARISONS` list in `benchmark.py`.
3. Add any new tables/indexes to `setup_schema.sql`.
4. Add a seed function to `setup_seed.py` and call it from `__main__`.

Run a single module to iterate quickly:

```bash
python3 -c "import importlib; print(importlib.import_module('comparisons.04_vectors.compare').run())"
```

---

## 📄 Notes & Limitations

The benchmark is single-machine, single-threaded, and uses uniform-random data (no skew, no concurrency). PostgreSQL connections are not pooled, the OS page cache is not purged between cold runs, and Elasticsearch/MongoDB/ChromaDB run in their default local configurations rather than clustered production setups. See the *Limitations* section of [`BENCHMARK_RESULTS.md`](./BENCHMARK_RESULTS.md) for the full list — treat these numbers as a directional comparison of *engines*, not a production sizing guide.

The repo does not currently ship a `LICENSE`; reach out to the maintainer before redistributing.
