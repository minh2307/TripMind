"""Airflow run isolation, durable attempt history and idempotent downstream triggers."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import psycopg

from pipelines.tripmind_de.settings import PipelineSettings

CONF_FIELDS = frozenset({
    "mode", "source_name", "province_code", "bbox", "replay", "start_date", "end_date",
    "source_snapshot_id", "dataset_path", "release_id", "source_snapshots", "silver_snapshots",
    "dq_evidence", "schema_evidence", "processing_date", "run_id",
    "drain_seconds", "max_records", "entity_ids", "source_filter",
})


def run_metadata(context: dict[str, Any], dag_id: str) -> dict[str, Any]:
    dag_run, ti = context.get("dag_run"), context.get("ti")
    supplied = {**(context.get("params") or {}), **(getattr(dag_run, "conf", None) or {})}
    conf = {k: v for k, v in supplied.items() if k in CONF_FIELDS}
    airflow_run_id = getattr(dag_run, "run_id", None) or context.get("run_id") or "manual"
    build_id = conf.get("run_id") or str(uuid.uuid5(uuid.NAMESPACE_URL, f"{dag_id}:{airflow_run_id}"))
    build_id = str(uuid.UUID(build_id))
    logical_date = context.get("logical_date") or datetime.now(timezone.utc)
    processing_date = date.fromisoformat(str(conf.get("processing_date") or logical_date.date()))
    for name in ("source_snapshots", "silver_snapshots"):
        snapshots = conf.get(name)
        if snapshots is not None and (not isinstance(snapshots, dict) or not snapshots
                or any(type(value) is not int or value <= 0 for value in snapshots.values())):
            raise ValueError("Run requires exact immutable snapshot IDs")
    return {**conf, "run_id": build_id, "processing_date": processing_date.isoformat(),
            "airflow_run_id": airflow_run_id, "dag_id": dag_id,
            "task_id": getattr(ti, "task_id", "process"), "attempt": getattr(ti, "try_number", 1)}


def run_directory(base: Path, metadata: dict[str, Any]) -> Path:
    return base / metadata["run_id"] / f"attempt-{metadata['attempt']}"


def execute_pipeline_attempt(
    context: dict[str, Any], dag_id: str, settings: PipelineSettings,
    operation: Callable[[Any, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    metadata = run_metadata(context, dag_id)
    attempt_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
        f"{dag_id}:{metadata['airflow_run_id']}:{metadata['task_id']}:{metadata['attempt']}"))
    # A separate committed attempt survives any rollback inside the processing operation.
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("""
            INSERT INTO pipeline_attempts (id,run_id,dag_id,airflow_run_id,task_id,attempt,status,processing_date,metadata_json)
            VALUES (%s,%s,%s,%s,%s,%s,'RUNNING',%s,%s::jsonb)
            ON CONFLICT (id) DO NOTHING
        """, (attempt_id, metadata["run_id"], dag_id, metadata["airflow_run_id"], metadata["task_id"],
              metadata["attempt"], metadata["processing_date"], json.dumps(metadata)))
        conn.commit()
        try:
            result = operation(conn, metadata)
        except Exception as exc:
            conn.rollback()
            conn.execute("""
                UPDATE pipeline_attempts SET status='FAILED',finished_at=NOW(),error_type=%s WHERE id=%s
            """, (type(exc).__name__, attempt_id))
            conn.execute("""
                INSERT INTO system_alerts (severity,alert_code,message,metadata_json)
                VALUES ('CRITICAL','PIPELINE_ATTEMPT_FAILED','Pipeline task attempt failed',%s::jsonb)
            """, (json.dumps({"attempt_id": attempt_id, "run_id": metadata["run_id"], "error_type": type(exc).__name__}),))
            conn.commit()
            raise
        forwarded = {key: value for key, value in result.items() if key in CONF_FIELDS}
        output = {**metadata, **result, "run_id": metadata["run_id"], "processing_date": metadata["processing_date"]}
        conn.execute("""
            UPDATE pipeline_attempts SET status='SUCCESS',finished_at=NOW(),metadata_json=%s::jsonb WHERE id=%s
        """, (json.dumps({**metadata, **forwarded}), attempt_id))
        conn.commit()
        return output


def trigger_followup(*, context: dict[str, Any], upstream_task: str, target_dag: str) -> dict[str, str]:
    from airflow.api.common.trigger_dag import trigger_dag
    from airflow.exceptions import DagRunAlreadyExists

    output = context["ti"].xcom_pull(task_ids=upstream_task)
    if not isinstance(output, dict) or not output.get("run_id"):
        raise ValueError("Missing upstream release/run metadata")
    conf = {key: value for key, value in output.items() if key in CONF_FIELDS}
    if conf.get("source_filter") and target_dag == "dag_gold_serving_sync":
        return {"dag_id": target_dag, "status": "HISTORICAL_QUERY_ONLY", "release_id": conf["release_id"]}
    run_id = f"pipeline-{conf['run_id']}"
    try:
        trigger_dag(dag_id=target_dag, run_id=run_id, conf=conf)
    except DagRunAlreadyExists:
        pass
    return {"dag_id": target_dag, "run_id": run_id}
