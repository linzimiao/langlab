#!/usr/bin/env python3
"""Local performance smoke test with explicit p95 budgets.

Starts the real API (uvicorn) against the configured PostgreSQL and measures
warm HTTP latency. This is a development budget, not a production SLO; results
are written to docs/health/performance.json for the quality snapshot.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "health" / "performance.json"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab")
SAMPLES = int(os.environ.get("PERF_SAMPLES", "25"))
WARMUP = 3
BUDGETS = {
    "health": 100.0,
    "videos": 100.0,
    "segment": 150.0,
    "cues": 150.0,
    "search": 150.0,
}
MIN_THROUGHPUT = 30.0


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def segment_id() -> str:
    with psycopg.connect(DATABASE_URL) as conn:
        return str(conn.execute("SELECT id FROM segments ORDER BY idx LIMIT 1").fetchone()[0])


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round(pct / 100 * (len(ordered) - 1)))))
    return ordered[index]


def wait_ready(client: httpx.Client, base: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if client.get(f"{base}/health", timeout=1.0).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError("API did not become ready")


def measure(client: httpx.Client, base: str, path: str) -> dict:
    for _ in range(WARMUP):
        client.get(f"{base}{path}")
    values: list[float] = []
    started = time.perf_counter()
    statuses = []
    for _ in range(SAMPLES):
        tick = time.perf_counter()
        response = client.get(f"{base}{path}")
        values.append((time.perf_counter() - tick) * 1000)
        statuses.append(response.status_code)
    elapsed = time.perf_counter() - started
    return {
        "path": path,
        "samples": SAMPLES,
        "statuses": sorted(set(statuses)),
        "p50_ms": round(percentile(values, 50), 2),
        "p95_ms": round(percentile(values, 95), 2),
        "max_ms": round(max(values), 2),
        "throughput_rps": round(SAMPLES / elapsed, 1),
    }


def main() -> int:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    sid = segment_id()
    paths = {
        "health": "/health",
        "videos": "/api/v1/videos",
        "segment": f"/api/v1/segments/{sid}",
        "cues": f"/api/v1/segments/{sid}/cues?limit=20",
        "search": "/api/v1/search?q=welcome",
    }
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "DATABASE_URL": DATABASE_URL,
        "RATE_LIMIT_PER_MINUTE": "100000",
        "LANG_LAB_ENV": "performance",
        "RESEARCH_PII_KEY": os.environ.get(
            "RESEARCH_PII_KEY", "performance-research-pii-key-not-for-production"
        ),
    }
    log = open("/tmp/langlab-performance-uvicorn.log", "wb")  # noqa: SIM115 - streamed to child process
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
        cwd=ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    results = []
    error = None
    try:
        with httpx.Client(timeout=5.0) as client:
            wait_ready(client, base)
            results = [measure(client, base, path) for path in paths.values()]
    except Exception as exc:  # keep the report honest when the probe cannot run
        error = f"{type(exc).__name__}: {exc}"
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        log.close()

    for item, (name, _) in zip(results, paths.items(), strict=True):
        item["name"] = name
        item["budget_p95_ms"] = BUDGETS[name]
        item["p95_pass"] = item["p95_ms"] <= BUDGETS[name]
        item["status_pass"] = item["statuses"] == [200]
        item["throughput_pass"] = item["throughput_rps"] >= MIN_THROUGHPUT
        item["pass"] = item["p95_pass"] and item["status_pass"] and item["throughput_pass"]

    passed = bool(results) and all(item["pass"] for item in results)
    report = {
        "schema": "langlab-performance/v1",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "environment": "local uvicorn + PostgreSQL",
        "samples_per_endpoint": SAMPLES,
        "warmup": WARMUP,
        "min_throughput_rps": MIN_THROUGHPUT,
        "budgets": BUDGETS,
        "endpoints": results,
        "status": "pass" if passed else "fail",
        "pass": passed,
        "error": error,
        "notes": "Development budget; not a production SLO. Re-run with make health.",
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if error:
        print(f"performance smoke error: {error}")
    for item in results:
        print(
            f"{item['name']:8} p50={item['p50_ms']:6.2f}ms p95={item['p95_ms']:6.2f}ms "
            f"budget={item['budget_p95_ms']:.0f}ms thr={item['throughput_rps']:.1f}/s "
            f"{'PASS' if item['pass'] else 'FAIL'}"
        )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
