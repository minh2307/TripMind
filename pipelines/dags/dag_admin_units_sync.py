"""Airflow DAG 1: Admin Units SCD Type 2 Sync (Manual Triggered, FR-ING-001)."""

from __future__ import annotations

from datetime import datetime, timedelta
import psycopg
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.admin_units_sync import sync_admin_units
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_sync() -> dict[str, int]:
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        return sync_admin_units(conn, settings)


with DAG(
    dag_id="dag_admin_units_sync",
    description="Sync 34-province 2-tier Vietnam administrative units (SCD Type 2) + 63 legacy aliases",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
    tags=["tripmind", "ingestion", "scd2"],
) as dag:
    PythonOperator(task_id="sync_admin_units_scd2", python_callable=_run_sync)
