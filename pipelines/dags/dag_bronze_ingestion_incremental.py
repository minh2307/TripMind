"""Airflow DAG 2: Incremental Bronze Ingestion + Backfill Support (FR-ING-002)."""

from __future__ import annotations

from datetime import datetime, timedelta
import psycopg
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator

from pipelines.tripmind_de.ingestion_job import run_bronze_job
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_bronze_ingest(**context) -> dict[str, object]:
    settings = get_pipeline_settings()
    params = context.get("params") or {}
    with psycopg.connect(settings.database_url) as conn:
        return run_bronze_job(conn, settings, params)


with DAG(
    dag_id="dag_bronze_ingestion_incremental",
    description="Incremental watermark & checksum-idempotent POI ingestion into Bronze Iceberg",
    start_date=datetime(2026, 12, 1),
    schedule="@daily",
    catchup=False,
    params={
        "mode": Param("osm", enum=["osm", "seed"]),
        "bbox": Param(None, type=["array", "null"], minItems=4, maxItems=4, items={"type": "number"}),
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
