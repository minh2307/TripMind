"""Reproducible HTTP benchmark runner for TripMind AI (T052).

Uses only Python stdlib + httpx (already pinned in requirements-dev.txt).
Honesty contract: never claims PASS for scenarios that were not executed.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SLO_P95_MS: dict[str, float] = {
    "search_crud": 300.0,
    "spatial": 500.0,
    "rag": 6000.0,
    "planner": 25000.0,
    "stream_ingest": 10000.0,
}
MAX_ERROR_RATE = 0.05


def percentile(values: list[float], pct: float) -> float:
    """Compute percentile via linear interpolation over sorted latency samples."""
    if not values:
        raise ValueError("values must not be empty")
    if not (0.0 <= pct <= 100.0):
        raise ValueError("pct must be between 0 and 100")
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(float(ordered[0]), 3)
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(float(ordered[low]), 3)
    weight = rank - low
    return round(float(ordered[low] + weight * (ordered[high] - ordered[low])), 3)


def summarize_scenario(
    name: str,
    latencies_ms: list[float],
    errors: int,
    total_requests: int,
    slo_p95_ms: float,
) -> dict[str, Any]:
    """Summarize scenario latency & error rate against its P95 SLO."""
    if total_requests == 0:
        return {
            "name": name,
            "count": 0,
            "errors": 0,
            "error_rate": 0.0,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "slo_p95_ms": slo_p95_ms,
            "status": "NOT_RUN",
        }
    error_rate = round(errors / total_requests, 4)
    p50 = percentile(latencies_ms, 50.0) if latencies_ms else None
    p95 = percentile(latencies_ms, 95.0) if latencies_ms else None
    p99 = percentile(latencies_ms, 99.0) if latencies_ms else None
    passed = (error_rate <= MAX_ERROR_RATE) and (p95 is not None) and (p95 <= slo_p95_ms)
    return {
        "name": name,
        "count": total_requests,
        "errors": errors,
        "error_rate": error_rate,
        "p50_ms": p50,
        "p95_ms": p95,
        "p99_ms": p99,
        "slo_p95_ms": slo_p95_ms,
        "status": "PASS" if passed else "FAIL",
    }


def _execute_scenario(
    name: str,
    request_fn: Callable[[httpx.Client], httpx.Response],
    *,
    base_url: str,
    concurrency: int,
    total_requests: int,
    timeout_seconds: float,
    transport: httpx.BaseTransport | None,
) -> dict[str, Any]:
    if total_requests <= 0:
        return summarize_scenario(name, [], 0, 0, SLO_P95_MS[name])

    def _one(_idx: int) -> tuple[float, bool]:
        start = time.perf_counter()
        try:
            with httpx.Client(base_url=base_url, timeout=timeout_seconds, transport=transport) as client:
                resp = request_fn(client)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return elapsed_ms, resp.status_code >= 400
        except Exception:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return elapsed_ms, True

    latencies: list[float] = []
    errors = 0
    workers = max(1, min(concurrency, total_requests))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for elapsed_ms, is_err in pool.map(_one, range(total_requests)):
            latencies.append(elapsed_ms)
            if is_err:
                errors += 1

    return summarize_scenario(name, latencies, errors, total_requests, SLO_P95_MS[name])


def measure_stream_ingest_samples(
    samples: int = 3,
    *,
    poll_timeout_ms: int = 1000,
    warm_up: bool = True,
    group_id: str = "tripmind-t052-benchmark",
) -> tuple[list[float], int]:
    """Produce valid feedback events to Kafka and measure warm consumer event-to-Bronze latency."""
    from kafka import KafkaProducer

    from pipelines.tripmind_de.kafka_microbatch import _consumer, consume_kafka_microbatch
    from pipelines.tripmind_de.settings import get_pipeline_settings

    settings = get_pipeline_settings()
    consumer = _consumer(settings, group_id, 500)
    producer = KafkaProducer(
        bootstrap_servers=settings.kafka_bootstrap_servers,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        key_serializer=lambda k: k.encode("utf-8"),
        acks="all",
        retries=3,
        request_timeout_ms=5000,
        max_block_ms=5000,
    )
    latencies_ms: list[float] = []
    errors = 0
    try:
        if warm_up:
            # Join consumer group and clear prior backlog before measuring steady-state latency.
            consume_kafka_microbatch(
                settings,
                group_id=group_id,
                max_records=500,
                poll_timeout_ms=poll_timeout_ms,
                consumer=consumer,
                trigger_handler=lambda _ev: None,
                refresh_handler=lambda _eid: None,
            )
        dest_id = str(uuid.uuid4())
        for _ in range(max(0, samples)):
            event_id = str(uuid.uuid4())
            payload = {
                "event_id": event_id,
                "event_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "schema_version": "1.0.0",
                "destination_id": dest_id,
                "issue_type": "WRONG_HOURS",
                "note_redacted": "t052_benchmark",
            }
            start = time.perf_counter()
            try:
                producer.send("poi_feedback_events", key=event_id, value=payload).get(timeout=5)
                producer.flush(timeout=5)
                result = consume_kafka_microbatch(
                    settings,
                    group_id=group_id,
                    max_records=50,
                    poll_timeout_ms=poll_timeout_ms,
                    consumer=consumer,
                    trigger_handler=lambda _ev: None,
                    refresh_handler=lambda _eid: None,
                )
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                if result.get("feedback_ingested", 0) >= 1:
                    latencies_ms.append(round(elapsed_ms, 3))
                else:
                    errors += 1
            except Exception:
                errors += 1
    finally:
        producer.close()
        consumer.close()
    return latencies_ms, errors


def run_http_benchmark(
    *,
    base_url: str,
    dataset_version: str,
    concurrency: int = 4,
    requests_per_scenario: int = 20,
    auth_token: str | None = None,
    province_code: str = "48",
    timeout_seconds: float = 60.0,
    transport: httpx.BaseTransport | None = None,
    stream_ingest_samples_ms: list[float] | None = None,
    stream_ingest_errors: int = 0,
) -> dict[str, Any]:
    """Run all 4 HTTP workload scenarios and return a structured benchmark report."""
    started = time.perf_counter()
    headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else {}

    scenarios: list[tuple[str, Callable[[httpx.Client], httpx.Response], int]] = [
        (
            "search_crud",
            lambda c: c.get(f"/api/v1/destinations?admin_unit={province_code}&page_size=20"),
            requests_per_scenario,
        ),
        (
            "spatial",
            lambda c: c.get("/api/v1/destinations/nearby?bbox=108.1,15.9,108.4,16.2"),
            requests_per_scenario,
        ),
        (
            "rag",
            lambda c: c.post(
                "/api/v1/ai/knowledge-query",
                json={"question": "Lịch sử Cầu Rồng Đà Nẵng?", "province_code": province_code, "top_k": 3},
                headers=headers,
            ),
            requests_per_scenario if (auth_token or transport is not None) else 0,
        ),
        (
            "planner",
            lambda c: c.post(
                "/api/v1/demo/agent/plan",
                json={"prompt": "Lịch trình 1 ngày tham quan Đà Nẵng", "transport_mode": "CAR", "num_days": 1},
                headers=headers,
            ),
            requests_per_scenario if (auth_token or transport is not None) else 0,
        ),
    ]

    results: dict[str, dict[str, Any]] = {}
    for name, fn, count in scenarios:
        results[name] = _execute_scenario(
            name,
            fn,
            base_url=base_url,
            concurrency=concurrency,
            total_requests=count,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )

    stream_samples = list(stream_ingest_samples_ms or [])
    stream_total = len(stream_samples) + max(0, stream_ingest_errors)
    if stream_total > 0:
        results["stream_ingest"] = summarize_scenario(
            "stream_ingest",
            stream_samples,
            max(0, stream_ingest_errors),
            stream_total,
            SLO_P95_MS["stream_ingest"],
        )
    else:
        results["stream_ingest"] = summarize_scenario(
            "stream_ingest",
            [],
            0,
            0,
            SLO_P95_MS["stream_ingest"],
        )

    duration_seconds = round(time.perf_counter() - started, 3)
    statuses = {s["status"] for s in results.values()}
    if "FAIL" in statuses:
        overall = "FAIL"
    elif "NOT_RUN" in statuses:
        overall = "PARTIAL"
    else:
        overall = "PASS"

    return {
        "tool": "python-httpx-benchmark",
        "base_url": base_url,
        "dataset_version": dataset_version,
        "province_code": province_code,
        "concurrency": concurrency,
        "requests_per_scenario": requests_per_scenario,
        "duration_seconds": duration_seconds,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "scenarios": results,
    }


def format_markdown_report(report: dict[str, Any]) -> str:
    """Render benchmark report JSON into a concise Markdown evidence table."""
    lines = [
        "# TripMind AI Performance Benchmark Report (T052)",
        "",
        f"- **Dataset version:** `{report['dataset_version']}`",
        f"- **Base URL:** `{report['base_url']}`",
        f"- **Concurrency:** `{report['concurrency']}`",
        f"- **Duration (s):** `{report['duration_seconds']}`",
        f"- **Timestamp (UTC):** `{report['timestamp_utc']}`",
        f"- **Overall status:** `{report['overall_status']}`",
        "",
        "| Scenario | Count | Errors | Error Rate | P50 (ms) | P95 (ms) | P99 (ms) | SLO P95 (ms) | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for name in ("search_crud", "spatial", "rag", "planner", "stream_ingest"):
        s = report["scenarios"][name]
        p50 = "-" if s["p50_ms"] is None else f"{s['p50_ms']:.2f}"
        p95 = "-" if s["p95_ms"] is None else f"{s['p95_ms']:.2f}"
        p99 = "-" if s["p99_ms"] is None else f"{s['p99_ms']:.2f}"
        lines.append(
            f"| `{name}` | {s['count']} | {s['errors']} | {s['error_rate']:.2%} | "
            f"{p50} | {p95} | {p99} | {s['slo_p95_ms']:.0f} | **{s['status']}** |"
        )
    return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run TripMind AI HTTP performance benchmark (T052).")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--requests-per-scenario", type=int, default=20)
    parser.add_argument("--auth-token", default=None)
    parser.add_argument("--province-code", default="48")
    parser.add_argument("--include-stream-ingest", action="store_true")
    parser.add_argument("--stream-samples", type=int, default=3)
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument("--output-md", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    stream_samples: list[float] = []
    stream_errors = 0
    if args.include_stream_ingest:
        stream_samples, stream_errors = measure_stream_ingest_samples(samples=args.stream_samples)
    report = run_http_benchmark(
        base_url=args.base_url,
        dataset_version=args.dataset_version,
        concurrency=args.concurrency,
        requests_per_scenario=args.requests_per_scenario,
        auth_token=args.auth_token,
        province_code=args.province_code,
        stream_ingest_samples_ms=stream_samples,
        stream_ingest_errors=stream_errors,
    )
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md = format_markdown_report(report)
    if args.output_md:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(md, encoding="utf-8")
    print(md)
    return 0 if report["overall_status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
