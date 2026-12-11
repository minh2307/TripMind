"""Airflow DAG 3: Kafka Feedback & Telemetry Micro-Batch Consumer (FR-ING-003)."""

from __future__ import annotations

from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.kafka_microbatch import consume_kafka_microbatch
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_microbatch() -> dict[str, int]:
    return consume_kafka_microbatch(get_pipeline_settings())


with DAG(
    dag_id="dag_kafka_feedback_microbatch",
    description="Consume poi_feedback_events & search_telemetry_events into Bronze Iceberg + DLQ",
    start_date=datetime(2026, 12, 1),
    schedule="*/5 * * * *",
    catchup=False,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=1)},
    tags=["tripmind", "kafka", "streaming"],
) as dag:
    PythonOperator(task_id="consume_kafka_to_bronze", python_callable=_run_microbatch)
