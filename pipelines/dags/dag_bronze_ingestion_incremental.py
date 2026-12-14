"""Airflow DAG 2: Incremental Bronze Ingestion + Backfill Support (FR-ING-002)."""

from __future__ import annotations

from datetime import datetime, timedelta
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.ingestion_job import run_bronze_job
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt, trigger_followup
from pipelines.tripmind_de.gold_release import SOURCE_TABLES, pin_snapshots
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_bronze_ingest(**context) -> dict[str, object]:
    settings = get_pipeline_settings()

    def operation(conn, metadata):
        params = {**(context.get("params") or {}), **metadata}
        result = run_bronze_job(conn, settings, params)
        # Preserve an explicit historical POI pin and capture the other immutable inputs once.
        snapshots = {**pin_snapshots(get_iceberg_catalog(settings), SOURCE_TABLES),
                     **(metadata.get("source_snapshots") or {}), **(result.get("source_snapshots") or {})}
        return {**result, "source_snapshots": snapshots}

    return execute_pipeline_attempt(context, "dag_bronze_ingestion_incremental", settings, operation)


def _trigger_silver(**context):
    return trigger_followup(
        context=context, upstream_task="ingest_bronze_incremental", target_dag="dag_silver_transform_dq"
    )


with DAG(
    dag_id="dag_bronze_ingestion_incremental",
    description="Incremental watermark & checksum-idempotent POI ingestion into Bronze Iceberg",
    start_date=datetime(2026, 12, 1),
    schedule=None,  # Enable a schedule only after a bounded source/province request is configured.
    is_paused_upon_creation=True,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(minutes=60),
    catchup=False,
    params={
        "mode": Param("osm", enum=["osm", "wikidata", "backfill", "seed"]),
        "bbox": Param(None, type=["array", "null"], minItems=4, maxItems=4, items={"type": "number"}),
        "source_name": Param("OSM_OVERPASS_GEOFABRIK", type="string"),
        "province_code": Param("ALL", type="string"),
        "replay": Param(False, type="boolean"),
        "entity_ids": Param([], type="array", items={"type": "string"}),
        "start_date": Param(None, type=["string", "null"]),
        "end_date": Param(None, type=["string", "null"]),
        "source_snapshot_id": Param(None, type=["integer", "null"]),
    },
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=2),
        "retry_exponential_backoff": True,
        "execution_timeout": timedelta(minutes=30),
        "max_retry_delay": timedelta(minutes=5),
    },
    tags=["tripmind", "bronze", "ingestion"],
) as dag:
    ingest_task = PythonOperator(task_id="ingest_bronze_incremental", python_callable=_run_bronze_ingest)
    trigger_silver = PythonOperator(task_id="trigger_silver_transform", python_callable=_trigger_silver)
    ingest_task >> trigger_silver
