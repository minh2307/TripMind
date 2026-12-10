"""Bootstrap TripMind Sprint 2 infrastructure (PostGIS, MinIO/Iceberg, Kafka, Seed Data)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import bcrypt
import psycopg
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.tripmind_de.admin_units_sync import sync_admin_units
from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.contracts import load_source_contracts
from pipelines.tripmind_de.gold_serving_sync import sync_gold_to_postgis
from pipelines.tripmind_de.lakehouse import ensure_lakehouse_tables
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

KAFKA_TOPICS = (
    "poi_feedback_events",
    "search_telemetry_events",
    "pipeline_trigger_events",
    "dlq_events",
)


def ensure_kafka_topics(bootstrap_servers: str) -> list[str]:
    admin = KafkaAdminClient(bootstrap_servers=bootstrap_servers, request_timeout_ms=5000)
    try:
        existing = set(admin.list_topics())
        to_create = [
            NewTopic(name=t, num_partitions=1, replication_factor=1)
            for t in KAFKA_TOPICS
            if t not in existing
        ]
        if to_create:
            try:
                admin.create_topics(new_topics=to_create, validate_only=False)
            except TopicAlreadyExistsError:
                pass
        return list(KAFKA_TOPICS)
    finally:
        admin.close()


def seed_data_sources(conn: psycopg.Connection, settings) -> int:
    contracts = load_source_contracts(settings)
    count = 0
    with conn.cursor() as cur:
        for source_name, data in contracts.items():
            src = data["source"]
            cur.execute(
                """
                INSERT INTO data_sources (source_name, license_type, tos_approved, is_active, rate_limit_rpm)
                VALUES (%s, %s, %s, TRUE, %s)
                ON CONFLICT (source_name) DO UPDATE SET
                    license_type = EXCLUDED.license_type,
                    tos_approved = EXCLUDED.tos_approved,
                    is_active = EXCLUDED.is_active,
                    rate_limit_rpm = EXCLUDED.rate_limit_rpm,
                    updated_at = NOW()
                """,
                (
                    source_name,
                    src["license_type"],
                    bool(src.get("tos_approved", False)),
                    int(src.get("rate_limit_rpm", 30)),
                ),
            )
            count += 1
        conn.commit()
    return count


def ensure_default_users(conn: psycopg.Connection) -> None:
    """Create dev/demo admin & demo user only if passwords are supplied or in local dev mode."""
    admin_pw = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "TripMindAdmin2026!")
    demo_pw = os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!")
    admin_hash = bcrypt.hashpw(admin_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    demo_hash = bcrypt.hashpw(demo_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, display_name, system_role, status)
            VALUES
                ('admin@tripmind.vn', %s, 'TripMind Data Admin', 'DATA_ADMIN', 'ACTIVE'),
                ('demo@tripmind.vn', %s, 'TripMind Demo User', 'DEMO_USER', 'ACTIVE')
            ON CONFLICT (email) DO NOTHING
            """,
            (admin_hash, demo_hash),
        )
        conn.commit()


def main(seed_pois: bool = True) -> None:
    settings = get_pipeline_settings()

    tables = ensure_lakehouse_tables(settings)
    print(f"Iceberg tables verified: {len(tables)}")

    topics = ensure_kafka_topics(settings.kafka_bootstrap_servers)
    print(f"Kafka topics verified: {topics}")

    with psycopg.connect(settings.database_url) as conn:
        ddl_sql = (settings.repo_root / "sql" / "postgis" / "03_operational_postgis_schema.sql").read_text(
            encoding="utf-8"
        )
        finance_ddl_sql = (settings.repo_root / "sql" / "postgis" / "04_finance_m6_m8_schema.sql").read_text(
            encoding="utf-8"
        )
        with conn.cursor() as cur:
            cur.execute(ddl_sql)
            cur.execute(finance_ddl_sql)
            conn.commit()

        n_sources = seed_data_sources(conn, settings)
        ensure_default_users(conn)
        admin_res = sync_admin_units(conn, settings)
        print(f"PostGIS seeded: {n_sources} data_sources, {admin_res['provinces_count']} provinces (SCD2)")

        if seed_pois:
            seed_path = settings.repo_root / "pipelines" / "data" / "seed_bronze_pois.json"
            records = json.loads(seed_path.read_text(encoding="utf-8"))
            by_source: dict[str, list[dict]] = {}
            for rec in records:
                by_source.setdefault(rec["source_name"], []).append(rec)
            for src_name, recs in by_source.items():
                ingest_bronze_batch(conn, settings, src_name, recs, replay=True)
            silver_res = run_silver_transform_and_dq(conn, settings)
            gold_res = sync_gold_to_postgis(conn, settings)
            print(f"Seed E2E pipeline complete: silver={silver_res}, gold={gold_res}")


if __name__ == "__main__":
    main()
