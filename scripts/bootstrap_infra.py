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
from pipelines.tripmind_de.gold_dbt_runner import run_dbt_gold_marts
from pipelines.tripmind_de.lakehouse import ensure_lakehouse_tables
from pipelines.tripmind_de.rag_embeddings_sync import sync_rag_embeddings
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

KAFKA_TOPICS = (
    "poi_feedback_events",
    "search_telemetry_events",
    "affiliate_click_events",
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
    """Create dev/demo admin, demo traveler, and sample tour guide accounts."""
    admin_pw = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "TripMindAdmin2026!")
    demo_pw = os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!")
    guide_pw = os.getenv("BOOTSTRAP_GUIDE_PASSWORD", "TripMindGuide2026!")
    admin_hash = bcrypt.hashpw(admin_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    demo_hash = bcrypt.hashpw(demo_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    guide_hash = bcrypt.hashpw(guide_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, display_name, system_role, status)
            VALUES
                ('admin@tripmind.vn', %s, 'TripMind Data Admin', 'DATA_ADMIN', 'ACTIVE'),
                ('demo@tripmind.vn', %s, 'TripMind Demo User', 'DEMO_USER', 'ACTIVE'),
                ('guide@tripmind.vn', %s, 'TripMind Local Guide', 'TOUR_GUIDE', 'ACTIVE')
            ON CONFLICT (email) DO NOTHING
            """,
            (admin_hash, demo_hash, guide_hash),
        )
        cur.execute(
            """
            INSERT INTO guide_profiles (user_id, display_name, bio, verified_contributions_count, is_verified_local_guide, commission_tier)
            SELECT id, display_name, 'Tho dia Da Nang - Hoi An', 5, TRUE, 'VERIFIED_45'
            FROM users WHERE email = 'guide@tripmind.vn'
            ON CONFLICT (user_id) DO NOTHING
            """
        )
        conn.commit()


def seed_affiliate_partners(conn: psycopg.Connection) -> int:
    """Seed default Non-OTA affiliate partners across the 4 SRS service groups."""
    partners = [
        ("BookingStayVN", "HOTEL", "https://partners.tripmind.vn/hotel", "sub_id", 45_000),
        ("LocalFoodGuideVN", "FOOD", "https://partners.tripmind.vn/food", "sub_id", 20_000),
        ("TicketPlayVN", "ACTIVITY", "https://partners.tripmind.vn/activity", "sub_id", 35_000),
        ("MoveEasyVN", "TRANSPORT", "https://partners.tripmind.vn/transport", "sub_id", 25_000),
    ]
    with conn.cursor() as cur:
        for name, group, url, param, comm in partners:
            cur.execute(
                """
                INSERT INTO affiliate_partners (partner_name, service_group, base_url, tracking_param_name, default_net_commission_vnd, is_active)
                VALUES (%s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (partner_name) DO UPDATE SET
                    service_group = EXCLUDED.service_group,
                    base_url = EXCLUDED.base_url,
                    default_net_commission_vnd = EXCLUDED.default_net_commission_vnd,
                    is_active = TRUE
                """,
                (name, group, url, param, comm),
            )
        conn.commit()
    return len(partners)


def ingest_approved_seed_records(conn, settings, records) -> dict:
    contracts = load_source_contracts(settings)
    batches: dict[str, list[dict]] = {}
    skipped = 0
    for record in records:
        source = record["source_name"]
        policy = contracts.get(source, {}).get("source", {})
        if policy.get("tos_approved") is not True or policy.get("ingestion_mode") == "manual_qa_only":
            skipped += 1
            continue
        batches.setdefault(source, []).append(record)
    results = [ingest_bronze_batch(conn, settings, source, rows, replay=True) for source, rows in batches.items()]
    return {"batches": results, "skipped_unapproved": skipped}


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
        guide_ddl_sql = (settings.repo_root / "sql" / "postgis" / "05_guide_affiliate_schema.sql").read_text(
            encoding="utf-8"
        )
        rag_ddl_sql = (settings.repo_root / "sql" / "postgis" / "06_ai_rag_pgvector_schema.sql").read_text(
            encoding="utf-8"
        )
        trips_ddl_sql = (settings.repo_root / "sql" / "postgis" / "07_user_trips_stops_schema.sql").read_text(
            encoding="utf-8"
        )
        with conn.cursor() as cur:
            cur.execute(ddl_sql)
            cur.execute(finance_ddl_sql)
            cur.execute(guide_ddl_sql)
            cur.execute(rag_ddl_sql)
            cur.execute(trips_ddl_sql)
            for filename in ("08_quarantine_review.sql", "09_gold_release.sql", "10_pipeline_attempts.sql"):
                cur.execute((settings.repo_root / "sql" / "postgis" / filename).read_text())
            conn.commit()

        n_sources = seed_data_sources(conn, settings)
        n_partners = seed_affiliate_partners(conn)
        ensure_default_users(conn)
        admin_res = sync_admin_units(conn, settings)
        print(f"PostGIS seeded: {n_sources} data_sources, {n_partners} affiliate_partners, {admin_res['provinces_count']} provinces (SCD2)")

        if seed_pois:
            seed_path = settings.repo_root / "pipelines" / "data" / "seed_bronze_pois.json"
            records = json.loads(seed_path.read_text(encoding="utf-8"))
            seed_result = ingest_approved_seed_records(conn, settings, records)
            print(f"Seed records skipped for unapproved sources: {seed_result['skipped_unapproved']}")
            silver_res = run_silver_transform_and_dq(conn, settings)
            release = run_dbt_gold_marts(conn, settings, source_snapshots=silver_res["source_snapshots"],
                                         silver_snapshots=silver_res["silver_snapshots"],
                                         dq_evidence=silver_res["dq_evidence"],schema_evidence=silver_res["schema_evidence"])
            gold_res = sync_gold_to_postgis(conn, settings, release_id=release["release_id"])
            rag_res = sync_rag_embeddings(conn)
            print(f"Seed E2E pipeline complete: silver={silver_res}, gold={gold_res}, rag={rag_res}")


if __name__ == "__main__":
    main()
