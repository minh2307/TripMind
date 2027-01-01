"""Unit tests for the T052 performance benchmark harness (no live services required)."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.performance.run_benchmark import (
    SLO_P95_MS,
    format_markdown_report,
    percentile,
    run_http_benchmark,
    summarize_scenario,
)


def test_percentile_quantiles_and_validation() -> None:
    samples = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    assert percentile(samples, 50.0) == 55.0
    assert percentile(samples, 95.0) == 95.5
    assert percentile(samples, 99.0) == 99.1
    assert percentile([42.5], 95.0) == 42.5

    with pytest.raises(ValueError, match="empty"):
        percentile([], 95.0)
    with pytest.raises(ValueError, match="between 0 and 100"):
        percentile([1.0], 101.0)


def test_summarize_scenario_honest_statuses() -> None:
    not_run = summarize_scenario("stream_ingest", [], 0, 0, SLO_P95_MS["stream_ingest"])
    assert not_run["status"] == "NOT_RUN"
    assert not_run["p95_ms"] is None

    ok = summarize_scenario("search_crud", [12.0, 25.0, 40.0, 80.0], 0, 4, 300.0)
    assert ok["status"] == "PASS"
    assert ok["p95_ms"] <= 300.0

    slow = summarize_scenario("search_crud", [100.0, 250.0, 450.0, 600.0], 0, 4, 300.0)
    assert slow["status"] == "FAIL"

    err_high = summarize_scenario("spatial", [10.0, 20.0], 1, 2, 500.0)
    assert err_high["status"] == "FAIL"
    assert err_high["error_rate"] == 0.5


def test_run_http_benchmark_with_mock_transport_and_markdown_report() -> None:
    seen_dest_params: list[dict[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/destinations":
            seen_dest_params.append(dict(request.url.params))
            return httpx.Response(200, json={"items": []})
        if request.url.path == "/api/v1/destinations/nearby":
            return httpx.Response(200, json={"items": []})
        if request.url.path == "/api/v1/ai/knowledge-query":
            return httpx.Response(200, json={"answer": "ok"})
        if request.url.path == "/api/v1/demo/agent/plan":
            return httpx.Response(200, json={"days": []})
        return httpx.Response(404)

    report = run_http_benchmark(
        base_url="http://mock.local",
        dataset_version="golden_seed_v1",
        concurrency=2,
        requests_per_scenario=4,
        auth_token="test-token",
        transport=httpx.MockTransport(_handler),
    )

    assert len(seen_dest_params) == 4
    for params in seen_dest_params:
        assert params.get("admin_unit") == "48"
        assert params.get("page_size") == "20"
        assert "province_code" not in params
        assert "limit" not in params

    assert report["dataset_version"] == "golden_seed_v1"
    assert report["overall_status"] == "PARTIAL"
    assert report["scenarios"]["search_crud"]["status"] == "PASS"
    assert report["scenarios"]["spatial"]["status"] == "PASS"
    assert report["scenarios"]["rag"]["status"] == "PASS"
    assert report["scenarios"]["planner"]["status"] == "PASS"
    assert report["scenarios"]["stream_ingest"]["status"] == "NOT_RUN"

    md = format_markdown_report(report)
    assert "golden_seed_v1" in md
    assert "`stream_ingest`" in md
    assert "**NOT_RUN**" in md


def test_k6_workload_contains_required_srs_thresholds() -> None:
    k6_path = ROOT / "tests" / "performance" / "k6_workload.js"
    assert k6_path.exists()
    content = k6_path.read_text(encoding="utf-8")
    for expected in ("p(95)<300", "p(95)<500", "p(95)<6000", "p(95)<25000", "DATASET_VERSION", "admin_unit=", "page_size=20"):
        assert expected in content


def test_run_http_benchmark_includes_stream_ingest_samples_and_errors() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [], "answer": "ok", "days": []})

    ok_report = run_http_benchmark(
        base_url="http://mock.local",
        dataset_version="golden_seed_v1_candidate",
        concurrency=2,
        requests_per_scenario=2,
        auth_token="test-token",
        transport=httpx.MockTransport(_handler),
        stream_ingest_samples_ms=[1200.0, 2400.0, 3100.0],
        stream_ingest_errors=0,
    )
    assert ok_report["overall_status"] == "PASS"
    assert ok_report["scenarios"]["stream_ingest"]["status"] == "PASS"
    assert ok_report["scenarios"]["stream_ingest"]["count"] == 3
    assert ok_report["scenarios"]["stream_ingest"]["errors"] == 0

    slow_report = run_http_benchmark(
        base_url="http://mock.local",
        dataset_version="golden_seed_v1_candidate",
        concurrency=2,
        requests_per_scenario=2,
        auth_token="test-token",
        transport=httpx.MockTransport(_handler),
        stream_ingest_samples_ms=[10500.0],
        stream_ingest_errors=0,
    )
    assert slow_report["overall_status"] == "FAIL"
    assert slow_report["scenarios"]["stream_ingest"]["status"] == "FAIL"

    err_report = run_http_benchmark(
        base_url="http://mock.local",
        dataset_version="golden_seed_v1_candidate",
        concurrency=2,
        requests_per_scenario=2,
        auth_token="test-token",
        transport=httpx.MockTransport(_handler),
        stream_ingest_samples_ms=[500.0],
        stream_ingest_errors=1,
    )
    assert err_report["overall_status"] == "FAIL"
    assert err_report["scenarios"]["stream_ingest"]["errors"] == 1
    assert err_report["scenarios"]["stream_ingest"]["count"] == 2
    assert err_report["scenarios"]["stream_ingest"]["status"] == "FAIL"
