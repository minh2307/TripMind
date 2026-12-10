"""Airflow DAG 2: Incremental Bronze Ingestion + Backfill Support (FR-ING-002)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
import psycopg
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator

from tripmind_de.bronze_ingestion import ingest_bronze_batch
from tripmind_de.settings import get_pipeline_settings


def _run_bronze_ingest(**context) -> dict[str, object]:
    settings = get_pipeline_settings()
    params = context.get("params") or {}
    source_name = params.get("source_name", "OSM_OVERPASS_GEOFABRIK")
    province_code = params.get("province_code", "ALL")
    replay = bool(params.get("replay", False))

    sample_file = settings.repo_root / "pipelines" / "data" / "seed_bronze_pois.json"
    records = json.loads(sample_file.read_text(encoding="utf-8")) if sample_file.exists() else []
    filtered = [r for r in records if r.get("source_name") == source_name] if source_name != "ALL" else records
    if province_code != "ALL":
        filtered = [r for r in filtered if r.get("province_code") == province_code]

    with psycopg.connect(settings.database_url) as conn:
        return ingest_bronze_batch(
            db_conn=conn,
            settings=settings,
            source_name=source_name if source_name != "ALL" else "OSM_OVERPASS_GEOFABRIK",
            records=filtered,
            province_code=province_code,
            replay=replay,
        )


with DAG(
    dag_id="dag_bronze_ingestion_incremental",
    description="Incremental watermark & checksum-idempotent POI ingestion into Bronze Iceberg",
    start_date=datetime(2026, 12, 1),
    schedule="@daily",
    catchup=False,
    params={
        "source_name": Param("OSM_OVERPASS_GEOFABRIK", type="string"),
        "province_code": Param("ALL", type="string"),
        "replay": Param(False, type="boolean"),
    },
    default_args={"retries": 3, "retry_delay": timedelta(minutes=2)},
    tags=["tripmind", "bronze", "ingestion"],
) as dag:
    ingest_task = PythonOperator(task_id="ingest_bronze_incremental", python_callable=_run_bronze_ingest)
    trigger_silver = TriggerDagRunOperator(
        task_id="trigger_silver_transform",
        trigger_dag_id="dag_silver_transform_dq",
        wait_for_completion=False,
    )
    ingest_task >> trigger_silver
