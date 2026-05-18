# Repository Guidelines

## Project Overview

**Stack Cannibalizer** — a benchmark suite comparing PostgreSQL against traditional databases/services across 10 workload categories. Answers the question: *can you replace MongoDB, Redis, Elasticsearch, et al with just PostgreSQL?*

Each comparison module runs identical workloads against both stacks, measures cold (1st run, no caches) and hot (best of 4 subsequent runs) timings, and reports results.

## Architecture & Data Flow

```
benchmark.py                           ← master runner
  → importlib.import_module() per comparison module
  → 5 iterations per module (1 cold + 4 warm, best = hot)
  → parse string results → compute min/max → colored terminal output

setup_seed.py                          ← one-shot data population
  → setup_schema.sql (PG tables, extensions, indexes, partitions, RLS)
  → 13 seed functions: PG (7 tables), MongoDB, ES, ChromaDB, TimescaleDB, Redis

comparisons/NN_category/compare.py     ← 10 modules, uniform interface
  → setup_traditional()     # connect to external service
  → setup_postgres()        # connect to PG (unix socket /tmp, db stack_compare)
  → bench_*()               # raw benchmarks, return seconds
  → run(**kwargs) → dict[str, str]  # public entry point
```

**Key invariant:** Every comparison module exports `run() → dict[str, str]` where keys are metric labels and values are `"0.1234s (200 reads)"` strings. Traditional keys DON'T start with `pg_`; PostgreSQL keys DO.

## Key Directories

| Directory | Purpose |
|---|---|
| `comparisons/01_documents/` | MongoDB vs PG JSONB (reads, GIN queries, nested filters) |
| `comparisons/02_queue/` | Redis RPOP vs PG SELECT FOR UPDATE SKIP LOCKED |
| `comparisons/03_search/` | Elasticsearch vs PG TSVector + pg_trgm |
| `comparisons/04_vectors/` | ChromaDB vs pgvector + HNSW (ANN + hybrid) |
| `comparisons/05_gis/` | Shapely STRtree vs PG Point + GiST |
| `comparisons/06_timeseries/` | TimescaleDB hypertable vs PG partitioning + BRIN |
| `comparisons/07_analytics/` | Pandas vs PG materialized views |
| `comparisons/08_api/` | Express REST vs direct SQL + row-level security |
| `comparisons/09_cache/` | Redis GET/SET vs PG UNLOGGED table |
| `comparisons/10_auth/` | Python bcrypt vs PG pgcrypto |

## Development Commands

```bash
# Full benchmark (10 comparisons, 5 iterations, cold+hot, ~10 min)
KMP_DUPLICATE_LIB_OK=TRUE python3 benchmark.py

# Individual comparison (any single module)
python3 -c "
import importlib
mod = importlib.import_module('comparisons.02_queue.compare')
print(mod.run())
"

# Re-seed everything (takes ~5 min at 10x scale)
python3 setup_seed.py

# Truncate + reseed from scratch
psql -U postgres -d stack_compare -f setup_schema.sql
python3 setup_seed.py

# Test Express API server alone
cd comparisons/08_api && node server.js
```

## Code Conventions & Common Patterns

### Module Interface (every compare.py)
```python
DB = "dbname=stack_compare user=postgres host=/tmp"  # unix socket

def setup_traditional():
    # connect to external service, create indexes if needed
    return connection

def setup_postgres():
    # connect to PG, register_vector() if using pgvector
    return psycopg2.connect(DB)

def bench_something(conn, n=200):
    t0 = time.perf_counter()
    for _ in range(n):
        # do work
    return time.perf_counter() - t0

def run(reads=1000, queries=100):
    # orchestrates setup → bench → cleanup
    return {"metric_name": f"{t:.4f}s ({n} reads)"}
```

### PostgreSQL connections
- Always via Unix socket: `dbname=stack_compare user=postgres host=/tmp`
- `psycopg2.connect()` per connection — no pooling
- `psycopg2.extras.execute_values()` for bulk inserts in seed script (page_size=500–2000)
- `pgvector.psycopg2.register_vector(conn)` required before reading/writing vector columns

### External service URLs
- MongoDB: `mongodb://localhost:27017`, db `stack_compare`
- Elasticsearch: `http://localhost:9200`, index `articles`
- Redis: `localhost:6379`, db 0

### Timing
- Always `time.perf_counter()` (monotonic, high-res)
- Per-iteration timing wraps the entire `mod.run()` call
- Result strings parsed by `parse_ms()`: split on `'s'`, take leading float, ×1000 → ms

### Error handling in runner
- Module import wrapped in try/except → skip comparison on failure
- `run()` returning `{"error": ...}` → abort that comparison's iterations
- Failed COLD iteration → skip entire comparison
- `parse_ms()` returns None on malformed strings → dropped silently from HOT min

## Important Files

| File | Role |
|---|---|
| `benchmark.py` | Master runner: COMPARISONS list, cold/hot logic, result display |
| `setup_schema.sql` | All PG tables (10), extensions (4), indexes (8), 24 partitions, 1 MV, RLS |
| `setup_seed.py` | Seed 13 functions, 10x scale, batch insert patterns |
| `comparisons/08_api/server.js` | Express API server launched as subprocess by compare.py |
| `BENCHMARK_RESULTS.md` | Human-readable report from last full run |
| `benchmark_results.json` | Machine-readable results: `comparisons[{id, name, tests[{metric, cold_ms, hot_ms}]}]` |

## Runtime/Tooling Preferences

- **Python**: 3.13 (Homebrew), no virtualenv — global site-packages
- **Node.js**: 24 (Homebrew), for Express API server only (`comparisons/08_api/`)
- **PostgreSQL**: 16 via Homebrew at `/opt/homebrew/opt/postgresql@16/`, socket at `/tmp`
- **Extensions**: pgvector (compiled from source for PG16), pg_trgm (built-in), timescaledb (compiled), pgcrypto (built-in)
- **MongoDB**: Community 8 via Homebrew tap `mongodb/brew`
- **Elasticsearch**: 7.17.4 via `elastic/tap`, requires JDK 17 (set `ES_JAVA_HOME`), `xpack.ml.enabled: false`
- **Redis**: Homebrew, default port
- **ChromaDB**: Python library, persistent on-disk mode
- **No package manager** — pip3 for Python, npm for 08_api only
- **No virtualenv, no Makefile, no .gitignore** — expect globally installed deps

## Testing & QA

- No formal test framework — benchmark runs ARE the tests
- Each `compare.py` can be run standalone: `python3 -c "import importlib; ..."`
- Verify services: `curl localhost:9200`, `mongosh --eval "db.ping()"`, `redis-cli ping`, `pg_isready`
- Data integrity: `psql -d stack_compare -c "SELECT count(*) FROM events"` → expect 1,000,000
- Cold/hot validation: speedup ratios are printed when >1.15× (anything below = noise)
- Adding a new comparison:
  1. Create `comparisons/NN_name/compare.py` with the standard interface
  2. Add to `benchmark.py` COMPARISONS list
  3. Add schema to `setup_schema.sql` (if PG tables needed)
  4. Add seed function to `setup_seed.py` + call in `__main__`
