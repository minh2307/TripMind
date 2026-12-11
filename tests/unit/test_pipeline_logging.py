"""Observe real wrapper output rather than mocking the logging framework."""

import inspect
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from pipelines.tripmind_de.observability import (
    configure_pipeline_logging,
    observed_pipeline,
    pipeline_run_id,
)


def events(capsys):
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


def test_success_logs_safe_counters_and_uses_the_returned_run_id(capsys):
    result = {"records_in": 3, "records_out": 2, "password": 12345, "raw_payload": "test-only-private"}

    @observed_pipeline("example")
    def job():
        result["pipeline_run_id"] = pipeline_run_id()
        return result

    assert job() is result
    start, end = events(capsys)
    assert [start["event"], end["event"]] == ["pipeline_started", "pipeline_completed"]
    for event in (start, end):
        assert event["job"] == "example"
        assert event["pipeline_run_id"] == result["pipeline_run_id"]
        uuid.UUID(event["trace_id"])
        assert event["timestamp"].endswith("Z")
    assert start["trace_id"] == end["trace_id"]
    assert end["duration_ms"] >= 0
    assert end["metrics"] == {"records_in": 3, "records_out": 2}
    assert "test-only-private" not in json.dumps([start, end])
    assert "12345" not in json.dumps([start, end])


def test_error_is_reraised_without_serializing_its_message(capsys):
    error = RuntimeError("test-only-password-in-exception")

    @observed_pipeline("failure")
    def job():
        raise error

    with pytest.raises(RuntimeError) as caught:
        job()
    assert caught.value is error
    start, failed = events(capsys)
    assert failed["event"] == "pipeline_failed"
    assert failed["level"] == "ERROR"
    assert failed["error_type"] == "RuntimeError"
    assert failed["pipeline_run_id"] == start["pipeline_run_id"]
    assert failed["duration_ms"] >= 0
    assert "test-only-password-in-exception" not in json.dumps([start, failed])


def test_nested_jobs_share_trace_and_keep_distinct_run_ids(capsys):
    @observed_pipeline("child")
    def child():
        return {"records_in": 2}

    @observed_pipeline("parent")
    def parent():
        return child()

    parent()
    records = events(capsys)
    assert [r["job"] for r in records] == ["parent", "child", "child", "parent"]
    assert len({r["trace_id"] for r in records}) == 1
    assert records[0]["pipeline_run_id"] == records[3]["pipeline_run_id"]
    assert records[1]["pipeline_run_id"] == records[2]["pipeline_run_id"]
    assert records[0]["pipeline_run_id"] != records[1]["pipeline_run_id"]


def test_failure_does_not_leak_context_into_the_next_job(capsys):
    @observed_pipeline("first")
    def first():
        raise ValueError("synthetic failure")

    @observed_pipeline("second")
    def second():
        return None

    with pytest.raises(ValueError):
        first()
    second()
    records = events(capsys)
    assert records[0]["trace_id"] != records[2]["trace_id"]
    assert records[0]["pipeline_run_id"] != records[2]["pipeline_run_id"]


def test_parallel_invocations_keep_context_isolated(capsys):
    barrier = threading.Barrier(2)

    @observed_pipeline("parallel")
    def job():
        before = pipeline_run_id()
        barrier.wait(timeout=5)
        assert pipeline_run_id() == before
        return before

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: job(), range(2)))
    records = events(capsys)
    assert len(records) == 4
    assert len(set(results)) == 2
    assert {r["pipeline_run_id"] for r in records} == set(results)
    assert len({r["trace_id"] for r in records}) == 2


def test_configuration_does_not_duplicate_logs_or_replace_root_handlers(capsys):
    root_handlers = tuple(logging.getLogger().handlers)
    for _ in range(3):
        configure_pipeline_logging()

    @observed_pipeline("configured")
    def job():
        return None

    job()
    assert len(events(capsys)) == 2
    assert tuple(logging.getLogger().handlers) == root_handlers


def test_non_dict_result_is_preserved_and_not_serialized(capsys):
    result = ["test-only-private-result"]

    @observed_pipeline("list_result")
    def job():
        return result

    assert job() is result
    records = events(capsys)
    assert records[-1]["metrics"] == {}
    assert "test-only-private-result" not in json.dumps(records)


def test_metrics_exclude_booleans_nonfinite_and_non_numeric_values(capsys):
    @observed_pipeline("metrics")
    def job():
        return {"records_in": True, "records_out": float("nan"), "chunks_upserted": "secret", "skipped_unchanged": 4}

    job()
    assert events(capsys)[-1]["metrics"] == {"skipped_unchanged": 4}


def test_wrapped_job_retains_its_call_signature():
    def job(settings, *, replay=False):
        return settings, replay

    wrapped = observed_pipeline("signature")(job)
    assert inspect.signature(wrapped) == inspect.signature(job)


def test_cli_stdout_remains_a_single_result_document(capsys):
    @observed_pipeline("cli")
    def job():
        return {"records_out": 2}

    print(json.dumps(job()))
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"records_out": 2}
    assert len([json.loads(line) for line in captured.err.splitlines()]) == 2
