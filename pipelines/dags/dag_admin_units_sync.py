"""Airflow DAG 1: Admin Units SCD Type 2 Sync (Manual Triggered, FR-ING-001)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.admin_units_sync import load_admin_units_dataset, sync_admin_units
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_sync(**context) -> dict[str, object]:
    settings = get_pipeline_settings()

    def operation(conn, metadata):
        path = metadata.get("dataset_path")
        dataset = load_admin_units_dataset(Path(path), settings) if path else None
        return sync_admin_units(conn, settings, dataset=dataset)

    return execute_pipeline_attempt(context, "dag_admin_units_sync", settings, operation)


with DAG(
    dag_id="dag_admin_units_sync",
    description="Sync 34-province 2-tier Vietnam administrative units (SCD Type 2) + 63 legacy aliases",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    is_paused_upon_creation=True,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(minutes=60),
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=2),
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=30),
    },
    tags=["tripmind", "ingestion", "scd2"],
) as dag:
    PythonOperator(task_id="sync_admin_units_scd2", python_callable=_run_sync)
