"""Airflow DAG 6: Volume Anomaly Gate & Atomic Gold -> PostGIS Sync (FR-OBS-003, FR-API-001)."""

from __future__ import annotations

from datetime import datetime, timedelta
import psycopg
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.gold_serving_sync import sync_gold_to_postgis
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_sync() -> dict[str, object]:
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        return sync_gold_to_postgis(conn, settings)


with DAG(
    dag_id="dag_gold_serving_sync",
    description="Check Volume Anomaly Gate (<= 20% drop) and atomically sync Gold to PostGIS + flush Redis",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
    tags=["tripmind", "gold", "serving"],
) as dag:
    PythonOperator(task_id="sync_gold_postgis", python_callable=_run_sync)
