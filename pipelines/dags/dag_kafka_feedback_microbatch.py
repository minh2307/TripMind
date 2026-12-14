"""Airflow DAG 3: Kafka Feedback & Telemetry Micro-Batch Consumer (FR-ING-003)."""

from __future__ import annotations

from datetime import datetime, timedelta
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.kafka_microbatch import drain_kafka
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt
from pipelines.tripmind_de.quarantine_replay import schedule_approved_replays
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_microbatch(**context) -> dict[str, object]:
    settings = get_pipeline_settings()
    def consume(conn, meta):
        review_actions = schedule_approved_replays(conn)
        result = drain_kafka(settings, duration_seconds=meta.get("drain_seconds", 300),
                             max_records=meta.get("max_records", 500))
        return {**result, "reviews_scheduled": review_actions["scheduled_count"]}
    return execute_pipeline_attempt(context, "dag_kafka_feedback_microbatch", settings, consume)


with DAG(
    dag_id="dag_kafka_feedback_microbatch",
    description="Continuously drain four event topics into durable Bronze, DLQ and idempotent pipeline actions",
    start_date=datetime(2026, 12, 1),
    schedule="@continuous",
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(minutes=15),
    is_paused_upon_creation=True,
    params={"drain_seconds": Param(300, type="integer", minimum=1, maximum=3600),
            "max_records": Param(500, type="integer", minimum=1, maximum=10000)},
    default_args={"retries": 2, "retry_delay": timedelta(seconds=5),
                  "retry_exponential_backoff": True, "max_retry_delay": timedelta(seconds=20),
                  "execution_timeout": timedelta(minutes=10)},
    tags=["tripmind", "kafka", "streaming"],
) as dag:
    PythonOperator(task_id="consume_kafka_to_bronze", python_callable=_run_microbatch)
