"""Airflow DAG 5: dbt Gold Star Schema Marts & Iceberg Snapshot (FR-TRN-003)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta
import psycopg
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator

from pipelines.tripmind_de.gold_dbt_runner import run_dbt_gold_marts
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_dbt() -> dict[str, object]:
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        return run_dbt_gold_marts(conn, settings, dbt_bin=os.getenv("TRIPMIND_DBT_EXECUTABLE", "dbt"))


with DAG(
    dag_id="dag_dbt_gold_marts",
    description="Run dbt Gold Star Schema models and dbt tests, then snapshot to Gold Iceberg",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
    tags=["tripmind", "gold", "dbt"],
) as dag:
    dbt_task = PythonOperator(task_id="run_dbt_gold_marts", python_callable=_run_dbt)
    trigger_sync = TriggerDagRunOperator(
        task_id="trigger_gold_serving_sync",
        trigger_dag_id="dag_gold_serving_sync",
        wait_for_completion=False,
    )
    dbt_task >> trigger_sync
