"""Run only in the Airflow image with dedicated PostgreSQL/Kafka endpoints."""

import os
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("airflow")
import pendulum
import psycopg
from airflow.models import DagBag, DagRun, TaskInstance
from airflow.utils.session import create_session
from airflow.utils.state import DagRunState
from psycopg import sql
from psycopg.conninfo import make_conninfo
from kafka.errors import NoBrokersAvailable

from migrations.baseline import baseline_sql
from pipelines.tripmind_de import kafka_microbatch
from pipelines.tripmind_de.lakehouse import ensure_lakehouse_tables, get_iceberg_catalog
from pipelines.tripmind_de.pipeline_control import trigger_followup
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    not os.getenv("PHASE2_DATABASE_URL") or not os.getenv("PHASE2_KAFKA_BOOTSTRAP_SERVERS"),
    reason="Requires dedicated Phase2 endpoints and initialized Airflow metastore",
)
ROOT = Path(__file__).resolve().parents[2]


def test_real_airflow_task_failure_retry_metadata_and_idempotent_dispatch(tmp_path, monkeypatch):
    dsn = os.environ["PHASE2_DATABASE_URL"]
    schema = f"phase2_airflow_{uuid.uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    dsn = make_conninfo(dsn, options=f"-c search_path={schema},public")
    with psycopg.connect(dsn) as conn:
        for script in baseline_sql():
            conn.execute(script)
        conn.execute((ROOT / "sql/postgis/08_quarantine_review.sql").read_text())
        conn.execute((ROOT / "sql/postgis/10_pipeline_attempts.sql").read_text())
    settings = replace(get_pipeline_settings(), database_url=dsn,
        kafka_bootstrap_servers=os.environ["PHASE2_KAFKA_BOOTSTRAP_SERVERS"])
    ensure_lakehouse_tables(settings)
    catalog = get_iceberg_catalog(settings)
    monkeypatch.setattr(kafka_microbatch, "get_iceberg_catalog", lambda _: catalog)
    bag = DagBag(dag_folder=str(ROOT / "pipelines/dags"), include_examples=False)
    assert bag.import_errors == {}
    bag.sync_to_db()
    dag = bag.dags["dag_kafka_feedback_microbatch"]
    task = dag.get_task("consume_kafka_to_bronze")
    namespace = task.python_callable.__globals__
    run_id = f"manual__phase2_{uuid.uuid4().hex}"
    execution = pendulum.now("UTC")
    run = dag.create_dagrun(run_id=run_id, execution_date=execution, state=DagRunState.RUNNING,
        conf={"drain_seconds": 2, "max_records": 500}, external_trigger=True, data_interval=(execution, execution))
    ti = TaskInstance(task=task, run_id=run.run_id)
    monkeypatch.setitem(namespace, "get_pipeline_settings", lambda: replace(settings, kafka_bootstrap_servers="127.0.0.1:1"))
    with pytest.raises(NoBrokersAvailable):
        ti.run(ignore_all_deps=True)
    # Actual Airflow retries import a fresh operator in a new task process.
    # Reusing PythonOperator's context-populated op_kwargs would render lazy accessors.
    task = DagBag(dag_folder=str(ROOT / "pipelines/dags"), include_examples=False).dags[dag.dag_id].get_task(task.task_id)
    namespace = task.python_callable.__globals__
    monkeypatch.setitem(namespace, "get_pipeline_settings", lambda: settings)
    ti = TaskInstance(task=task, run_id=run.run_id)
    ti.run(ignore_all_deps=True)
    with psycopg.connect(dsn) as conn:
        attempts = conn.execute("SELECT status FROM pipeline_attempts ORDER BY started_at").fetchall()
        assert attempts == [("FAILED",), ("SUCCESS",)]
        assert conn.execute("SELECT COUNT(*) FROM system_alerts WHERE alert_code='PIPELINE_ATTEMPT_FAILED'").fetchone()[0] == 1
    payload = {"run_id": str(uuid.uuid4()), "processing_date": "2026-12-12",
               "source_snapshots": {"bronze.raw_poi_events": 123}, "silver_snapshots": {"silver.destinations": 456},
               "release_id": "a" * 64, "source_filter": {"source_name": "OSM", "province_code": "48"}}
    class Upstream:
        def xcom_pull(self, task_ids):
            return payload
    for _ in range(2):
        trigger_followup(context={"ti": Upstream()}, upstream_task="process", target_dag="dag_dbt_gold_marts")
    with create_session() as session:
        runs = session.query(DagRun).filter(DagRun.dag_id == "dag_dbt_gold_marts",
            DagRun.run_id == f"pipeline-{payload['run_id']}").all()
        assert len(runs) == 1
        assert runs[0].conf == payload
    result = trigger_followup(context={"ti": Upstream()}, upstream_task="process", target_dag="dag_gold_serving_sync")
    assert result["status"] == "HISTORICAL_QUERY_ONLY"
    with create_session() as session:
        assert session.query(DagRun).filter(DagRun.dag_id == "dag_gold_serving_sync",
            DagRun.run_id == f"pipeline-{payload['run_id']}").count() == 0
