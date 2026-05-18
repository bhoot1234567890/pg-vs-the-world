# Benchmark Improvements

Practical fixes for the Stack Cannibalizer benchmark suite. Organized by impact, not pedantry.

---

## 1. Statistical Rigor

### 1.1 Increase iterations, report median not min
**Current:** 5 iterations (1 cold + 4 warm). Min-of-4 used as "hot."
**Fix:** 30+ iterations minimum. Report median ± IQR. Min-of-4 is picking the luckiest outlier, not measuring what the system typically does.

### 1.2 Report variance
**Current:** No standard deviation, no confidence intervals, no CV.
**Fix:** For every metric, report median ± IQR. If CV > 5%, don't call a "winner" — the difference isn't meaningful. A 15% spread with N=4 is noise, not signal.

### 1.3 Drop the 1.15× threshold
**Current:** Hard-coded `> 1.15` ratio flag with no statistical basis.
**Fix:** The threshold must come from the data. With tight variance, 5% can be real. With loose variance, 50% can be noise. Derive it from measured CV.

---

## 2. Fairness to Competitors

### 2.1 Pipeline Redis operations
**Current:** The cache benchmark does sequential `GET`/`SET` per key in a Python loop — one network round-trip per operation.
**Fix:** Use Redis pipelining or `MGET`/`MSET`. Fetching 5,000 keys in one round-trip vs 5,000 sequential calls is a 50–100× difference. **This is the single most consequential fairness bug in the entire suite.** It likely flips the cache benchmark result from "PG wins" to "Redis wins by a wide margin."

### 2.2 Match durability guarantees
**Current:** PG cache table is `UNLOGGED` (zero WAL, zero crash safety, zero replication). Redis default configuration does RDB snapshots + AOF persistence.
**Fix:** Either run Redis with `CONFIG SET save ""` + `CONFIG SET appendonly no` to match PG's zero-durability posture, or use a normal logged PG table. Document which choice was made. Don't silently compare a durable system to a non-durable one.

### 2.3 Use connection pooling everywhere
**Current:** `psycopg2.connect()` creates a new connection per `run()` call. pymongo's `MongoClient` pools by default. Redis-py pools too.
**Fix:** Use `psycopg2.pool` for PG, or disable pooling on the competitor side. All systems should have equivalent connection strategies.

### 2.4 Tune competitors for the queries they're actually running
**Current:** PG gets schema-level optimizations (GIN/GiST/BRIN/HNSW indexes, partitions, materialized views, RLS). Competitors get only what the seed script creates.

The real asymmetry isn't blanket config neglect — MongoDB has compound indexes, ES has text mappings, Redis needs no config for RPOP. The bigger issue is that the *queries* weren't all designed to be indexable on both sides (see §3.1).

That said, there are tunables worth setting:
- **Elasticsearch:** `refresh_interval: -1` during bulk load, then reset. Set heap to 50% of available RAM. Use `filter` context where scoring isn't needed.
- **ChromaDB:** Use client/server mode instead of embedded Python to eliminate per-call object construction overhead.
- **TimescaleDB:** Configure chunk sizing and compression to match the query time ranges.

---

## 3. Workload Design

### 3.1 Fix the JSONB nested query (the 72× problem)
**Current:** PG's nested document query:
```sql
WHERE doc->'metadata'->>'country' = 'US'
```
The GIN index on `doc` indexes keys/values for containment (`@>`), **not** path extraction (`->>`). This query does a sequential scan. MongoDB's equivalent IS indexed on `metadata.country`. The 72× result is measuring "indexed lookup vs full table scan," not BSON vs JSONB.
**Fix:** Either:
```sql
CREATE INDEX ON documents ((doc->'metadata'->>'country'));
```
…or rewrite the query to use containment (which GIN supports):
```sql
WHERE doc @> '{"metadata": {"country": "US"}}'
```
Verify with `EXPLAIN ANALYZE` that both sides use an index.

### 3.2 Validate that every query uses the intended index
**Current:** No `EXPLAIN` checks anywhere. Any query could be doing a full scan silently.
**Fix:** For every benchmarked query on every system, assert that the access path is an index scan (or document why it can't be). Report the access method alongside the timing.

### 3.3 Reframe the "category" comparisons
Three comparisons are testing a thesis, not doing database-vs-database head-to-heads. That's fine — just frame them correctly:

- **08 API (Express vs raw SQL):** This isn't a DB comparison — it's testing the claim that you can skip the API server entirely. If you accept the video's premise ("just connect directly to PG"), this is actually the most honest test in the suite. Keep it, but label it "Architecture comparison," not "Database comparison."
- **05 GIS (Shapely vs PG Point+GiST):** Same pattern — testing "do spatial math in app code or in the DB." Valid as a thesis test. Rename to reflect that.
- **07 Analytics (Pandas vs PG MV):** This one has a real fairness problem. Pandas holds everything in RAM. PG's MV reads from disk. Either (a) set `shared_buffers` large enough that the MV fits entirely in RAM, or (b) compare against DuckDB (in-process OLAP, same playing field as Pandas).

### 3.4 Use realistic data distributions
**Current:** Uniform random data (`random.randint`, `random.choices`).
**Fix:** Use Zipfian or log-normal distributions. Uniform data hides hot spots, skew, and correlation that stress real query planners and index structures.

### 3.5 Add mixed-workload tests
**Current:** Each test is a single operation type in isolation.
**Fix:** Add concurrent read+write tests. This is where PG's MVCC and Redis's single-threaded event loop would show materially different behavior.

---

## 4. Verification

### 4.1 Check result correctness
**Current:** No benchmark verifies that results are correct. A query returning zero rows or wrong aggregates silently "wins."
**Fix:** After every run, assert:
- Row counts match expected values
- Aggregate values match a pre-computed checksum
- Both systems return identical results (same rows, same order, same numeric precision)

### 4.2 Measure resource consumption, not just wall-clock time
**Fix:** Also collect:
- CPU time (`time.process_time()` or `getrusage()`)
- Memory high-water mark (PG: `shared_buffers` usage; Redis: `used_memory_rss`; Mongo: `wiredTiger.cache.bytes currently in cache`)
- Disk I/O (PG: `blks_read`/`blks_hit` from `pg_stat_database`)

---

## 5. Reproducibility

### 5.1 Pin package versions + provide setup script
**Current:** No `requirements.txt`, no `package-lock.json`, no version pins.
**Fix:** Add `requirements.txt` with pinned versions. Add a `setup.sh` that installs all services via Homebrew with explicit versions. Skip Docker — bare-metal testing is the point here, adding a virtualization layer introduces its own variance.

### 5.2 Document PostgreSQL configuration
**Current:** PG uses default settings on a 64GB machine (likely 128MB `shared_buffers`).
**Fix:** Dump `SHOW ALL` at benchmark start. At minimum report: `shared_buffers`, `effective_cache_size`, `work_mem`, `random_page_cost`, `max_parallel_workers_per_gather`. The current defaults mean PG may be running with RAM artificially constrained.

### 5.3 Purge OS caches between cold runs
**Current:** "Cold" = first of 5 iterations. No explicit cache purge.
**Fix:** `sudo purge` on macOS before each cold run. Verify by checking that first-read latency matches disk speed, not RAM speed.

### 5.4 Stabilize CPU frequency
**Current:** M1 Max uses dynamic frequency scaling with no governor control.
**Fix:** At minimum: close other apps, connect to power, disable App Nap, document that frequency wasn't locked. Use `sudo powermetrics` to verify stability during runs.

---

## 6. Presentation

### 6.1 Show absolute numbers alongside ratios
**Fix:** Always show raw times. A 72× speedup from 21ms to 1.5s is material; a 72× speedup from 1μs to 72μs is not. The reader needs absolute values to judge materiality.

### 6.2 Add a limitations section to the results report
**Fix:** Explicitly list:
- Systems and queries that received more tuning attention
- Configurations known to be suboptimal
- Tests where the workload doesn't represent real usage
- Statistical caveats (low N, no variance)
- What these results can and cannot be used to decide

---

## Priority Order

| Priority | What | Effort | Impact |
|---|---|---|---|
| **P0** | Pipeline Redis operations (§2.1) | Low | Flips cache benchmark result |
| **P0** | Fix JSONB nested query index (§3.1) | Low | 72× Mongo "win" evaporates |
| **P0** | Match durability guarantees (§2.2) | Low | Cache benchmark becomes honest |
| **P1** | Verify result correctness (§4.1) | Medium | Catches silently wrong queries |
| **P1** | Validate index usage on all queries (§3.2) | Medium | Ensures fair comparisons |
| **P1** | Increase iterations + report variance (§1.1–1.3) | Medium | Makes "winner" claims defensible |
| **P1** | Pin versions + setup script (§5.1) | Medium | Anyone can reproduce |
| **P2** | Document PG config (§5.2) | Low | Reveals hidden asymmetry |
| **P2** | Purge caches + stabilize CPU (§5.3–5.4) | Low | Cleaner cold measurements |
| **P2** | Connection pooling parity (§2.3) | Low | Removes per-iteration connect overhead |
| **P2** | Tune competitor configs for queries run (§2.4) | Medium | Fairer ES/ChromaDB/TimescaleDB results |
| **P2** | Realistic data distributions (§3.4) | Medium | Tests what real data looks like |
| **P3** | Resource consumption metrics (§4.2) | Medium | Explains *why* something is faster |
| **P3** | Reframe category comparisons (§3.3) | Low | Better labels, Pandas asymmetry fix |
| **P3** | Mixed-workload tests (§3.5) | High | Tests MVCC vs single-threaded behavior |
| **P3** | Better presentation (§6.1–6.2) | Low | Reader can judge materiality |

---

## References

- Heiser, G. *"Gernot's List of Systems Benchmarking Crimes."* https://gernot-heiser.org/benchmarking-crimes.html
- Raasveldt, M., Holanda, P., Gubner, T., Mühleisen, H. (2018). *"Fair Benchmarking Considered Difficult: Common Pitfalls In Database Performance Testing."* DBTest'18. https://doi.org/10.1145/3209950.3209955
- Nikolaev, S. *"10 Principles of Proper Database Benchmarking."* https://db-benchmarks.com/principles-of-proper-benchmarking/
