"""Correlate structured job events with real PostGIS and Iceberg effects."""

import json
import os
import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.contracts import BreakingSchemaError
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Requires disposable PostGIS and Iceberg stack"
)


def structured_events(capsys):
    return [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]


def test_bronze_logs_match_persisted_run_and_hide_raw_payload(capsys):
    settings = get_pipeline_settings()
    marker = uuid.uuid4().hex[:10]
    record = {
        "source_record_id": f"logging-{marker}",
        "province_code": "48",
        "raw_name": "Logging integration fixture",
        "latitude": 16.06,
        "longitude": 108.22,
        "source_updated_at": datetime.now(timezone.utc).isoformat(),
        "raw_payload": {"password": "test-only-never-log-this", "name": "Logging integration fixture"},
    }
    with psycopg.connect(settings.database_url) as conn:
        result = ingest_bronze_batch(
            conn, settings, "OSM_OVERPASS_GEOFABRIK", [record], province_code="48", watermark_scope=f"48:log:{marker}"
        )
        events = structured_events(capsys)
        start, end = [event for event in events if event["job"] == "dag_bronze_ingestion_incremental"]
        assert start["pipeline_run_id"] == end["pipeline_run_id"] == result["pipeline_run_id"]
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, records_in, records_out FROM pipeline_runs WHERE id = %s::uuid",
                (result["pipeline_run_id"],),
            )
            assert cur.fetchone() == ("SUCCESS", 1, 1)
        assert end["metrics"]["records_inserted_iceberg"] == 1
        assert "test-only-never-log-this" not in json.dumps(events)
        assert record["source_record_id"] not in json.dumps(events)


def test_failed_silver_log_matches_failed_database_run(capsys):
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        with pytest.raises(BreakingSchemaError):
            run_silver_transform_and_dq(conn, settings, bronze_override=[{"raw_payload_json": "test-only-private"}])
        events = structured_events(capsys)
        start, failed = [event for event in events if event["job"] == "dag_silver_transform_dq"]
        assert failed["event"] == "pipeline_failed"
        assert failed["error_type"] == "BreakingSchemaError"
        assert start["pipeline_run_id"] == failed["pipeline_run_id"]
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM pipeline_runs WHERE id = %s::uuid", (failed["pipeline_run_id"],))
            assert cur.fetchone() == ("FAILED",)
        assert "test-only-private" not in json.dumps(events)
