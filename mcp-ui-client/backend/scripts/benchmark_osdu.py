#!/usr/bin/env python3
"""
OSDU Performance Benchmark

Measures real latency against live OSDU endpoints.
Run after performance fixes to establish baselines.

Usage:
    source venv/bin/activate
    python scripts/benchmark_osdu.py
"""

import asyncio
import time
import statistics
import httpx
import json

API = "http://localhost:8000"
RUNS = 10  # number of runs per endpoint for stable baselines


async def bench(name: str, method: str, path: str, body=None, runs=RUNS):
    """Benchmark a single endpoint, return timing stats."""
    times = []
    async with httpx.AsyncClient(timeout=60) as client:
        for i in range(runs):
            start = time.perf_counter()
            if method == "GET":
                resp = await client.get(f"{API}{path}")
            else:
                resp = await client.post(f"{API}{path}", json=body or {})
            elapsed_ms = (time.perf_counter() - start) * 1000
            times.append(elapsed_ms)
            status = resp.status_code

    median = statistics.median(times)
    p95 = sorted(times)[int(len(times) * 0.95)] if len(times) >= 2 else max(times)
    mn = min(times)

    print(f"  {name:40s}  min={mn:7.0f}ms  median={median:7.0f}ms  p95={p95:7.0f}ms  (n={runs})")
    return {"name": name, "min_ms": mn, "median_ms": median, "p95_ms": p95, "runs": runs}


async def main():
    print("=" * 80)
    print("OSDU Performance Benchmark (real API)")
    print("=" * 80)

    # Warm up — first request acquires token
    print("\nWarming up (token acquisition)...")
    start = time.perf_counter()
    async with httpx.AsyncClient(timeout=60) as c:
        resp = await c.get(f"{API}/api/settings/osdu/auth-status")
    warmup_ms = (time.perf_counter() - start) * 1000
    print(f"  Warmup: {warmup_ms:.0f}ms\n")

    results = []

    # --- Settings (local, no OSDU call) ---
    print("Settings (local):")
    results.append(await bench("GET /api/settings/osdu", "GET", "/api/settings/osdu"))
    results.append(await bench("GET /api/settings/osdu/auth-status", "GET", "/api/settings/osdu/auth-status"))

    # --- Search ---
    print("\nSearch (OSDU API):")
    results.append(await bench(
        "POST search-surveys (empty)",
        "POST", "/api/tools/osdu/search-surveys", {}
    ))
    results.append(await bench(
        "POST search-surveys (name filter)",
        "POST", "/api/tools/osdu/search-surveys", {"name_filter": "Volve"}
    ))
    results.append(await bench(
        "POST search-records (File.Generic)",
        "POST", "/api/tools/osdu/search-records",
        {"kind": "osdu:wks:dataset--File.Generic:1.0.0", "limit": 5}
    ))

    # --- SDMS ---
    print("\nSDMS (OSDU API):")
    results.append(await bench(
        "POST list-subprojects",
        "POST", "/api/tools/osdu/list-subprojects", {}
    ))
    results.append(await bench(
        "POST list-datasets (converter)",
        "POST", "/api/tools/osdu/list-datasets", {"subproject": "converter"}
    ))

    # --- Migration dry-run ---
    print("\nMigration (dry-run):")
    results.append(await bench(
        "POST migrate-sdms dry-run (converter)",
        "POST", "/api/tools/osdu/migrate-sdms",
        {"dry_run": True, "subprojects": ["converter"]},
        runs=3  # fewer runs, this is heavier
    ))

    # --- Connection test ---
    print("\nConnectivity:")
    results.append(await bench(
        "POST test-connection",
        "POST", "/api/settings/osdu/test"
    ))

    # Summary
    print("\n" + "=" * 80)
    print("BASELINE SUMMARY")
    print("=" * 80)
    print(f"{'Endpoint':40s}  {'Median':>10s}  {'P95':>10s}")
    print("-" * 65)
    for r in results:
        print(f"{r['name']:40s}  {r['median_ms']:7.0f} ms  {r['p95_ms']:7.0f} ms")

    # Save baselines
    baselines = {r["name"]: {"median_ms": r["median_ms"], "p95_ms": r["p95_ms"]} for r in results}
    out_path = "tests/osdu_baselines.json"
    with open(out_path, "w") as f:
        json.dump(baselines, f, indent=2)
    print(f"\nBaselines saved to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
