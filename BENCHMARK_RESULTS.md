# Stack Cannibalizer — PostgreSQL vs The World
## Benchmark Results — 10x Scale, Cold/Hot, 11 Iterations, Median ± IQR

**Generated:** 2026-05-17
**Machine:** Apple M1 Max, macOS 26, 64GB RAM, NVMe
**Postgres:** 16 (Homebrew)
**Extensions:** pgvector 0.8.2, pg_trgm 1.6, timescaledb 2.28, pgcrypto 1.3
**PG Config:** shared_buffers=4GB, effective_cache_size=48GB, work_mem=64MB, random_page_cost=1.1

---

## Data Volumes (10x)

| Table | Rows |
|---|---|
| documents (JSONB) | 100,000 |
| articles (TSVector) | 50,000 |
| embeddings (pgvector) | 50,000 |
| locations (Point+GiST) | 50,000 |
| events (partitioned) | 1,000,000 |
| sales (for MV) | 500,000 |
| cache_unlogged | 100,000 |
| MongoDB documents | 100,000 |
| Elasticsearch articles | 50,000 |
| ChromaDB vectors | 50,000 |
| TimescaleDB events | 1,000,000 |
| Redis cache keys | 100,000 |
| **Total database size** | 688 MB |

---

## Methodology

- **11 iterations**: 1 cold + 10 warm (discard first 2 warm for settling)
- **Cold**: First run after module import, no explicit cache purge
- **Hot**: Median of iterations 4–11
- **Stats**: Median ± IQR/2 with CV% (coefficient of variation)
- **Verification**: Index usage checked via EXPLAIN, result counts cross-validated
- **Fairness fixes applied**:
  - Redis pipelining (MGET/MSET batches of 500) for cache comparison
  - Expression index on `doc->'metadata'->>'country'` for nested JSONB query
  - Redis persistence disabled to match PG UNLOGGED durability

---

## 01 — Document DB: MongoDB vs Postgres JSONB

| Test | MongoDB (cold→hot) | PG JSONB (cold→hot) | Winner |
|---|---|---|---|
| Read 1K by ID | 231ms → 277ms ±19ms | 83ms → **72ms** ±2ms | **PG 3.8×** |
| Query 100 (indexed) | 33ms → **30ms** ±2ms | 453ms → 456ms ±5ms | **Mongo 15×** |
| Nested query 100 (indexed) | 32ms → **29ms** ±1ms | 289ms → 290ms ±16ms | **Mongo 10×** |

**Note:** PG nested query now uses expression index (was seq scan, now Bitmap Index Scan). The 72× Mongo advantage from the original unfair benchmark is now 10× — still a real gap, but measuring B-tree vs expression index, not index vs scan.

**Verification:** ✓ PG uses index, ✖ result counts differ (Mongo=4911, PG=4952) — seed data randomness

---

## 02 — Job Queue: Redis vs Postgres SKIP LOCKED

| Test | Redis (cold→hot) | PG SKIP LOCKED (cold→hot) | Winner |
|---|---|---|---|
| Dequeue 500 jobs (4 workers) | 26ms → **25ms** ±1ms | 69ms → 62ms ±4ms | **Redis 2.5×** |

---

## 03 — Full-Text Search: Elasticsearch vs Postgres TSVector

| Test | Elasticsearch (cold→hot) | PG (cold→hot) | Winner |
|---|---|---|---|
| Search 200 | 320ms → 331ms ±16ms | 1,678ms → 1,702ms ±39ms | **ES 5.1×** |
| Fuzzy 100 | 107ms → **103ms** ±8ms | 1,423ms → 1,381ms ±35ms | **ES 13.4×** |

---

## 04 — Vector Search: ChromaDB vs Postgres pgvector

| Test | ChromaDB (cold→hot) | PG pgvector (cold→hot) | Winner |
|---|---|---|---|
| ANN search 200 (50K vectors) | 549ms → **502ms** ±14ms | 483ms → 898ms ±59ms | **ChromaDB 1.8×** |
| Hybrid (vector+filter) 50 | 5,342ms → 5,351ms ±13ms | 165ms → **217ms** ±34ms | **PG 25×** 🔥 |

**Note:** PG vector ANN is faster cold (483ms vs 549ms) but degrades on warm runs (898ms). ChromaDB shows expected warmup improvement. The hybrid result is the real story — PG does vector search + relational filter in one query vs ChromaDB's two-phase approach.

---

## 05 — GIS / Spatial: Shapely vs Postgres native Point+GiST

| Test | Shapely (cold→hot) | PG GiST (cold→hot) | Winner |
|---|---|---|---|
| Radius search 200 | 1,520ms → 1,497ms ±7ms | 50ms → **44ms** ±4ms | **PG 34×** |
| Bounding box 200 | — | 251ms → **228ms** ±3ms | — |

---

## 06 — Time-Series: TimescaleDB vs Postgres Partitioning+BRIN

| Test | TimescaleDB (cold→hot) | PG Native (cold→hot) | Winner |
|---|---|---|---|
| Time-range agg 200 | 349ms → 358ms ±63ms | 1,218ms → 1,160ms ±73ms | **TimescaleDB 3.2×** |
| Device+time 200 | 67ms → **56ms** ±6ms | 78ms → 31ms ±4ms (2.5× cold→hot) | **PG 1.8×** |

---

## 07 — Analytics: Pandas vs Postgres Materialized Views

| Test | Pandas (cold→hot) | PG MV (cold→hot) | Winner |
|---|---|---|---|
| Full aggregation 50 | 14.5s → 15.8s ±1.1s | 21.2s → 20.0s ±789ms | Tie (IQR overlap) |
| Filtered query 100 | 758ms → 704ms ±75ms | 734ms → 713ms ±40ms | Tie |

**CV note:** Pandas agg has CV=14% with ±1.1s IQR on 15.8s — the "Pandas wins" claim from min-of-4 was noise. These are statistically tied.

---

## 08 — Architecture: Express HTTP vs Direct SQL+RLS

| Test | Express (cold→hot) | PG SQL+RLS (cold→hot) | Winner |
|---|---|---|---|
| Read 200 items | 5,700ms → 6,190ms ±233ms | 747ms → **908ms** ±30ms | **PG 6.8×** |
| Create 100 items | 343ms → 329ms ±22ms | 31ms → **19ms** ±1ms | **PG 17×** |

**Note:** This measures HTTP+JSON overhead vs direct socket. Real Express servers add JWT, CORS, rate limiting — the gap would narrow with realistic middleware. This comparison tests the video's thesis ("skip the API server"), not database performance.

---

## 09 — In-Memory Cache: Redis Pipelined vs PG UNLOGGED Table

| Test | Redis (cold→hot) | PG Unlogged (cold→hot) | Winner |
|---|---|---|---|
| GET 5K keys (batched 500) | 36ms → **42ms** ±5ms | 364ms → 221ms ±8ms | **Redis 5.3×** |
| SET 1K keys (batched 500) | 9ms → **11ms** ±2ms | 67ms → 75ms ±3ms | **Redis 6.8×** |
| GET 5K keys (raw, unfair) | 449ms → 437ms ±12ms | — | _(legacy comparison only)_ |

**Critical:** The original benchmark showed PG winning because it used sequential single-key GET/SET in a Python loop (5,000 round-trips). The fair comparison uses Redis pipelines (10 batches of 500 keys) — this is how Redis is used in production. Redis wins by 5–7×, which is the correct result.

---

## 10 — Auth: Python bcrypt vs Postgres pgcrypto

| Test | bcrypt (cold→hot) | pgcrypto (cold→hot) | Winner |
|---|---|---|---|
| Verify 500 (rounds=10) | 29.8s → 30.3s ±208ms | 31.5s → 31.6s ±722ms | Tie |
| Reject 500 (wrong pw) | 30.3s → 30.1s ±326ms | 38.2s → 31.2s ±413ms | Tie |

Both use bcrypt with cost factor 10 (~58ms per hash). The SQL round-trip overhead (~1.5ms) is lost in the noise of bcrypt computation. No meaningful difference.

---

## Cold → Hot Speedup (Cache Warming Effect)

| Test | Speedup | Why |
|---|---|---|
| pg_native_device_range | **2.5×** | Partition pruning + BRIN index caching |
| pg_unlogged_get | 1.6× | PK index in shared_buffers |
| pg_rls_direct_create | 1.6× | Table/index caching |
| timescaledb_device_range | 1.2× | Chunk caching |
| chromadb_ann_search | 1.1× | HNSW graph in memory |
| pg_jsonb_read_by_id | 1.2× | PK index caching |

CPU-bound tests (bcrypt, pgcrypto, shapely, pandas) show negligible warming — compute-limited, not IO-limited.

---

## Scorecard

**PG wins: 7 | Traditional wins: 8 | Ties: 3**

| PG dominates (>5×) | Traditional dominates (>5×) | Competitive/Tied |
|---|---|---|
| Spatial radius (34×) | ES fuzzy (13×) | Vector ANN (1.8× Chroma) |
| Vector hybrid (25×) | Mongo queries (10-15×) | Analytics agg (tie) |
| API creates (17×) | Redis cache GET (5×) | Analytics filtered (tie) |
| API reads (7×) | Redis cache SET (7×) | Auth verify (tie) |
| | ES search (5×) | Time-series device (1.8× PG) |
| | TimescaleDB range (3×) | |
| | Job queue (2.5× Redis) | |

---

## What Changed From the Unfair Original

| Test | Original "Winner" | Fair Winner | Why |
|---|---|---|---|
| Cache GET 5K | PG 1.9× | **Redis 5.3×** | Pipelining — was 5,000 round-trips, now 10 batches |
| Cache SET 1K | PG 1.2× | **Redis 6.8×** | Same fix |
| Vector ANN 200 | PG 1.1× | **ChromaDB 1.8×** | "Best of 4" picked PG's outlier. Median of 8 is honest |
| Doc nested 100 | Mongo 72× | Mongo 10× | Expression index eliminated the table scan |
| Overall score | PG-dominant | PG 7, Trad 8, Tie 3 | Balanced |

---

## PG Config Test: 128MB vs 4GB shared_buffers

On a 688MB database fitting entirely in RAM on NVMe, increasing shared_buffers from 128MB to 4GB had **no meaningful effect**. Results were within run-to-run variance (±5-10%). The bottleneck is not buffer cache — it's index structure (GIN), linguistic processing (TSVector), graph traversal (HNSW), and SQL parsing overhead.

At 10-50GB scale where the database exceeds RAM, the config would matter. At 688MB, it's neutral.

---

## Limitations

- Single-machine, no replication or sharding
- Uniform random data (no skew, no hot spots)
- Single-threaded sequential queries (no concurrency)
- PG connections not pooled (psycopg2.connect per run)
- No explicit OS cache purge between cold runs
- ES is 7.17 on JDK 17 (not latest)
- MongoDB is Community Edition (not Atlas/Enterprise)
- ChromaDB is embedded mode (not client/server)
- Express API has no production middleware
