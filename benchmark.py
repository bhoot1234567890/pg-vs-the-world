#!/usr/bin/env python3
"""
Stack Cannibalizer Benchmark Suite — 10x scale, cold/hot, 30 iterations, stats
================================================================================
Run with: python3 benchmark.py
"""
import sys, os, time, importlib, statistics, math

sys.path.insert(0, os.path.dirname(__file__))

COMPARISONS = [
    ("01 Document DB (MongoDB vs JSONB)",         "comparisons.01_documents.compare"),
    ("02 Job Queue (Redis vs SKIP LOCKED)",        "comparisons.02_queue.compare"),
    ("03 Full-Text Search (ES vs TSVector)",       "comparisons.03_search.compare"),
    ("04 Vector Search (ChromaDB vs pgvector)",    "comparisons.04_vectors.compare"),
    ("05 GIS (Shapely vs PG native Point+GiST)",   "comparisons.05_gis.compare"),
    ("06 Time-Series (TimescaleDB vs PG BRIN)",    "comparisons.06_timeseries.compare"),
    ("07 Analytics (Pandas vs PG Materialized View)", "comparisons.07_analytics.compare"),
    ("08 Architecture (Express HTTP vs Direct SQL+RLS)", "comparisons.08_api.compare"),
    ("09 Cache (Redis vs PG UNLOGGED table)",      "comparisons.09_cache.compare"),
    ("10 Auth (bcrypt vs pgcrypto)",               "comparisons.10_auth.compare"),
]

N_ITERATIONS = 11      # 1 cold + 10 warm
N_WARMUP_DISCARD = 2   # discard first 2 warm runs (settling)
COLD_ITER   = 0        # iteration index for cold
WARM_START  = 1        # first warm iteration
WARM_KEEP   = WARM_START + N_WARMUP_DISCARD  # first warm iteration we keep for stats

HEADER  = "\033[1;36m"
GREEN   = "\033[1;32m"
YELLOW  = "\033[1;33m"
RED     = "\033[1;31m"
RESET   = "\033[0m"
BOLD    = "\033[1m"
DIM     = "\033[2m"
CYAN    = "\033[1;36m"
MAGENTA = "\033[1;35m"

def format_time(ms):
    if ms < 1:
        return f"{ms*1000:.1f}μs"
    elif ms < 1000:
        return f"{ms:.1f}ms"
    else:
        return f"{ms/1000:.2f}s"

def parse_ms(value_str):
    try:
        num = value_str.split('s')[0].strip()
        return float(num) * 1000
    except Exception:
        return None

def describe(values):
    """Return median ± IQR from a list of millisecond values."""
    if not values or len(values) < 3:
        return None, None, None
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    median = statistics.median(sorted_vals)
    q1 = statistics.median(sorted_vals[:n//2])
    q3 = statistics.median(sorted_vals[(n+1)//2:])
    iqr = q3 - q1
    return median, q1, q3, iqr

def run_one_comparison(mod):
    try:
        return mod.run()
    except Exception as e:
        return {"error": str(e)}

def dump_pg_config():
    """Capture critical PG performance settings."""
    import psycopg2 as _pg
    conn = _pg.connect("dbname=stack_compare user=postgres host=/tmp")
    cur = conn.cursor()
    settings = [
        'shared_buffers', 'effective_cache_size', 'work_mem',
        'maintenance_work_mem', 'random_page_cost', 'effective_io_concurrency',
        'max_parallel_workers_per_gather', 'max_parallel_workers',
        'wal_level', 'max_wal_size', 'checkpoint_timeout',
        'server_version', 'data_directory'
    ]
    config = {}
    for s in settings:
        cur.execute("SELECT current_setting(%s)", (s,))
        config[s] = cur.fetchone()[0]
    cur.execute("SELECT pg_size_pretty(pg_database_size('stack_compare'))")
    config['db_size'] = cur.fetchone()[0]
    conn.close()
    return config

def main():
    print(f"{HEADER}{'='*80}{RESET}")
    print(f"{HEADER}  Stack Cannibalizer — 10x Scale, Cold vs Hot, {N_ITERATIONS}x Iterations{RESET}")
    print(f"{HEADER}  Stats: median ± IQR (discard first {N_WARMUP_DISCARD} warm runs){RESET}")
    print(f"{HEADER}{'='*80}{RESET}")
    print(f"  {DIM}Cold = 1st run (no caches). Hot = median of runs {WARM_KEEP+1}–{N_ITERATIONS}{RESET}")
    print()

    # Dump PG config
    try:
        config = dump_pg_config()
        print(f"  {MAGENTA}⊡ PostgreSQL Configuration:{RESET}")
        for k in ['shared_buffers', 'effective_cache_size', 'work_mem', 'random_page_cost',
                   'max_parallel_workers_per_gather', 'wal_level', 'db_size']:
            if k in config:
                print(f"  {DIM}  {k}: {config[k]}{RESET}")
    except Exception as e:
        print(f"  {DIM}  PG config unavailable: {e}{RESET}")
    print()
    all_results = {}

    for name, module_path in COMPARISONS:
        print(f"{BOLD}▸ {name}{RESET}")
        print(f"  {DIM}{'─'*70}{RESET}")

        try:
            mod = importlib.import_module(module_path)

            # Collect verification keys (not timing data)
            verify_data = {}
            timing_iterations = []

            for i in range(N_ITERATIONS):
                t0 = time.perf_counter()
                results = run_one_comparison(mod)
                elapsed = time.perf_counter() - t0

                if "error" in results:
                    print(f"  {RED}✖ Iteration {i}: {results['error']}{RESET}")
                    timing_iterations.append(None)
                    break

                # Separate verification keys from timing keys
                verify_keys = {k: v for k, v in results.items() if k.startswith("verify_") or k.startswith("pg_") and "explain" in k or k == "pg_nested_uses_index"}
                timing_iterations.append(({k: v for k, v in results.items() if k not in verify_keys and k != "error"}, elapsed))
                verify_data.update(verify_keys)

            if not timing_iterations or timing_iterations[0] is None:
                all_results[name] = {"error": "failed"}
                print()
                continue

            cold_results, cold_elapsed = timing_iterations[COLD_ITER]
            # Discard first N_WARMUP_DISCARD warm runs (settling), keep the rest
            warm_kept = [(r, e) for r, e in timing_iterations[WARM_KEEP:] if r is not None]

            # Collect all metric keys
            all_keys = set()
            for r, _ in timing_iterations:
                if r:
                    all_keys.update(r.keys())

            trad_keys = sorted([k for k in all_keys if not k.startswith("pg_") and k != "error" and not k.startswith("verify_")])
            pg_keys   = sorted([k for k in all_keys if k.startswith("pg_")])

            def collect_ms(key, iter_list):
                vals = []
                for r, _ in iter_list:
                    if r and key in r and r[key] is not None:
                        ms = parse_ms(r[key])
                        if ms is not None:
                            vals.append(ms)
                return vals

            # Print verification data
            if verify_data:
                print(f"  {MAGENTA}⊡ Verification:{RESET}")
                for k, v in sorted(verify_data.items()):
                    if k == "verify_error":
                        print(f"  {RED}  ✖ {v}{RESET}")
                    else:
                        print(f"  {DIM}  ✓ {k}: {v}{RESET}")

            # Print COLD
            print(f"  {CYAN}═══ COLD (1st run) ═══{RESET}")
            for key in trad_keys + pg_keys:
                cold_vals = collect_ms(key, [timing_iterations[COLD_ITER]])
                if cold_vals:
                    marker = "◉"
                    color  = YELLOW if key in trad_keys else GREEN
                    print(f"  {color}{marker}{RESET} {key:<42} {format_time(cold_vals[0])}")

            # Print HOT with statistics
            if warm_kept:
                n_warm = len(warm_kept)
                print(f"  {CYAN}═══ HOT (median of {n_warm} warm runs, discarded first {N_WARMUP_DISCARD}) ═══{RESET}")
                for key in trad_keys + pg_keys:
                    warm_vals = collect_ms(key, warm_kept)
                    if warm_vals and len(warm_vals) >= 3:
                        median, q1, q3, iqr = describe(warm_vals)
                    else:
                        median, q1, q3, iqr = None, None, None, None

                    if median is not None:
                        marker = "◉"
                        color  = YELLOW if key in trad_keys else GREEN
                        cold_vals = collect_ms(key, [timing_iterations[COLD_ITER]])
                        cold_val = cold_vals[0] if cold_vals else median
                        cv = (iqr / median * 100) if median > 0 else 0
                        ratio = cold_val / median if median > 0 else float('inf')
                        ratio_str = f"({ratio:.1f}x vs cold)" if ratio > 1.15 else ""
                        cv_str = f"{DIM}[CV={cv:.0f}%]{RESET}" if cv > 5 else ""
                        print(f"  {color}{marker}{RESET} {key:<42} {format_time(median)} ±{format_time(iqr/2)} {ratio_str} {cv_str}")

            total_wall = cold_elapsed + sum(e for _, e in warm_kept)
            print(f"  {DIM}Total wall time: {total_wall:.1f}s{RESET}")

            all_results[name] = {"cold": cold_results, "hot_stats": {}}
            for key in trad_keys + pg_keys:
                warm_vals = collect_ms(key, warm_kept)
                if warm_vals and len(warm_vals) >= 3:
                    med, q1, q3, iqr = describe(warm_vals)
                    all_results[name]["hot_stats"][key] = {"median": med, "q1": q1, "q3": q3, "iqr": iqr, "n": len(warm_vals)}

        except Exception as e:
            import traceback
            print(f"  {RED}✖ FAILED: {e}{RESET}")
            traceback.print_exc()
            all_results[name] = {"error": str(e)}

        print()

    # Grand Summary
    print(f"{HEADER}{'='*80}{RESET}")
    print(f"{HEADER}  Summary: Cold → Hot (median ± IQR){RESET}")
    print(f"{HEADER}{'='*80}{RESET}")
    print(f"  {'Category':<22} {'Traditional (cold→hot median)':<45} {'Postgres (cold→hot median)':<45}")
    print(f"  {'─'*22} {'─'*45} {'─'*45}")

    for name, module_path in COMPARISONS:
        if name not in all_results or "error" in all_results[name]:
            continue
        summary = all_results[name]

        trad_keys = [k for k in summary["cold"] if not k.startswith("pg_") and k != "error"]
        pg_keys   = [k for k in summary["cold"] if k.startswith("pg_")]

        def fmt_key(key):
            cold_ms = parse_ms(summary["cold"].get(key, ""))
            hot_data = summary.get("hot_stats", {}).get(key)
            if cold_ms and hot_data:
                return f"{format_time(cold_ms)} → {format_time(hot_data['median'])} ±{format_time(hot_data['iqr']/2)}"
            elif cold_ms:
                return f"{format_time(cold_ms)}"
            return "—"

        trad_main = trad_keys[0] if trad_keys else ""
        pg_main   = pg_keys[0] if pg_keys else ""

        trad_str = f"{trad_main}: {fmt_key(trad_main)}" if trad_main else "—"
        pg_str   = f"{pg_main}: {fmt_key(pg_main)}" if pg_main else "—"

        print(f"  {name:<22} {trad_str:<45} {pg_str:<45}")

    print()
    print(f"  {DIM}Run individual comparisons: python -c \"import importlib; ...\"{RESET}")
    print()

if __name__ == "__main__":
    main()
