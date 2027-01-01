"""End-to-End Integration Tests against live Docker infrastructure (TC-DE-001..008, TC-NAT-001..003)."""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psycopg
import pytest
from kafka import KafkaConsumer, KafkaProducer

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.tripmind_de.admin_units_sync import load_admin_units_dataset, sync_admin_units
from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.contracts import BreakingSchemaError, LicenseGateError, enforce_tos_gate
from pipelines.tripmind_de.gold_dbt_runner import run_dbt_gold_marts
from pipelines.tripmind_de.gold_serving_sync import sync_gold_to_postgis
from pipelines.tripmind_de.gold_release import ReleaseValidationError
from pipelines.tripmind_de.kafka_microbatch import consume_kafka_microbatch
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 with live Docker stack to execute E2E DE tests",
)


def test_tc_nat_001_002_34_provinces_and_scd2_evolution(tmp_path, monkeypatch) -> None:
    from pyiceberg.catalog.sql import SqlCatalog
    from pipelines.tripmind_de import admin_units_sync
    from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS

    settings = get_pipeline_settings()
    catalog = SqlCatalog("admin-test", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    catalog.create_namespace("bronze")
    table_schema, table_spec = TABLE_DEFINITIONS["bronze.raw_admin_units_vn"]
    catalog.create_table("bronze.raw_admin_units_vn", schema=table_schema, partition_spec=table_spec)
    monkeypatch.setattr(admin_units_sync, "get_iceberg_catalog", lambda _: catalog)
    with psycopg.connect(settings.database_url) as conn:
        schema = "admin_scd2_test_" + uuid.uuid4().hex[:12]
        conn.execute(f"CREATE SCHEMA {schema}")
        conn.execute(f"SET search_path TO {schema}, public")
        ddl = (ROOT / "sql/postgis/03_operational_postgis_schema.sql").read_text()
        conn.execute(ddl[:ddl.index("-- 5. APP-4")])
        conn.execute("INSERT INTO data_sources(source_name,license_type,tos_approved,is_active) VALUES ('GSO_GADM_VN','CC-BY-IGO-3.0_AND_MIT',TRUE,TRUE)")
        conn.commit()
        dataset = load_admin_units_dataset(ROOT / "pipelines/data/admin_units_vn_2025.json")
        assert sync_admin_units(conn, settings, dataset=dataset)["provinces_count"] == 34
        v2_dataset = json.loads(json.dumps(dataset))
        v2_dataset["version"] = "2026.01.01-v2-test"
        v2_dataset["effective_from"] = "2026-01-01"
        v2_dataset["communes"][0]["name"] = "Phường đổi tên"
        sync_admin_units(conn, settings, dataset=v2_dataset)
        assert conn.execute("SELECT COUNT(*) FROM administrative_units WHERE unit_code='48'").fetchone()[0] == 2
        assert conn.execute("""SELECT au.unit_code FROM administrative_units au
            JOIN administrative_unit_aliases aua ON aua.administrative_unit_id=au.id
            WHERE au.is_current AND aua.normalized_alias='quang nam'""").fetchone()[0] == "48"
        # Historical releases remain immutable; isolate this test instead of reactivating old SCD2 rows.
        with pytest.raises(ValueError, match="predates"):
            sync_admin_units(conn, settings, dataset=dataset)


def test_tc_de_001_tos_gate_watermark_and_replay_idempotency() -> None:
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        # Unapproved source must be blocked (BRL-ING-001)
        with pytest.raises(LicenseGateError):
            enforce_tos_gate(conn, "UNAPPROVED_SCRAPER_SOURCE")

        unique_tag = uuid.uuid4().hex[:8]
        batch1 = [
            {
                "source_record_id": f"wm-test-1-{unique_tag}",
                "province_code": "48",
                "raw_name": "Cầu Rồng Test",
                "latitude": 16.0611,
                "longitude": 108.2278,
                "source_updated_at": "2026-12-09T08:00:00Z",
                "raw_payload": {"category": "CULTURE", "name": "Cầu Rồng Test"},
            }
        ]
        res1 = ingest_bronze_batch(conn, settings, "OSM_OVERPASS_GEOFABRIK", batch1, province_code=f"48-{unique_tag}")
        assert res1["records_inserted_iceberg"] == 1

        # Replay same payload -> 0 duplicate rows inserted
        res_replay = ingest_bronze_batch(
            conn, settings, "OSM_OVERPASS_GEOFABRIK", batch1, province_code=f"48-{unique_tag}", replay=True
        )
        assert res_replay["records_inserted_iceberg"] == 0

        # Incremental watermark skips older timestamp, ingests only newer record
        batch2 = batch1 + [
            {
                "source_record_id": f"wm-test-2-{unique_tag}",
                "province_code": "48",
                "raw_name": "Cầu Sông Hàn Test",
                "latitude": 16.0722,
                "longitude": 108.2266,
                "source_updated_at": "2026-12-09T10:00:00Z",
                "raw_payload": {"category": "CULTURE", "name": "Cầu Sông Hàn Test"},
            }
        ]
        res2 = ingest_bronze_batch(conn, settings, "OSM_OVERPASS_GEOFABRIK", batch2, province_code=f"48-{unique_tag}")
        assert res2["records_filtered_by_watermark"] == 1
        assert res2["records_inserted_iceberg"] == 1


def test_tc_de_002_kafka_streaming_and_dlq_isolation() -> None:
    settings = get_pipeline_settings()
    dlq_captured: list[dict] = []

    valid_msgs = [
        json.dumps(
            {
                "event_id": str(uuid.uuid4()),
                "event_time": "2026-12-10T09:00:00Z",
                "schema_version": "1.0.0",
                "destination_id": str(uuid.uuid4()),
                "issue_type": "WRONG_HOURS",
                "suggested_fields": {"opening_hours": "07:00-19:00"},
                "note_redacted": "Test feedback",
            }
        ).encode("utf-8")
        for _ in range(10)
    ]
    bad_msgs = [b'{"broken": "missing_required"}', b"not-even-json"]

    # Live Kafka topic test: produce to Kafka and verify microbatch + DLQ
    producer = KafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers)
    for m in valid_msgs + bad_msgs:
        producer.send("poi_feedback_events", value=m).get(timeout=5)
    producer.flush()
    producer.close()

    res = consume_kafka_microbatch(
        settings,
        group_id=f"test-grp-{uuid.uuid4().hex[:6]}",
        max_records=100,
        poll_timeout_ms=4000,
        refresh_handler=lambda _eid: None,
    )
    assert res["feedback_ingested"] >= 10
    assert res["dlq_routed"] >= 2

    # Also verify DLQ topic actually received events
    dlq_consumer = KafkaConsumer(
        "dlq_events",
        bootstrap_servers=settings.kafka_bootstrap_servers,
        auto_offset_reset="earliest",
        consumer_timeout_ms=3000,
    )
    for rec in dlq_consumer:
        dlq_captured.append(json.loads(rec.value.decode("utf-8")))
    dlq_consumer.close()
    assert len(dlq_captured) >= 2


def test_tc_de_003_004_005_006_silver_dq_dbt_timetravel_and_anomaly() -> None:
    settings = get_pipeline_settings()
    catalog = get_iceberg_catalog(settings)

    with psycopg.connect(settings.database_url) as conn:
        # TC-DE-004: Breaking schema drift must halt Silver & preserve Gold PostGIS
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int FROM destinations")
            gold_count_before = cur.fetchone()[0]

        with pytest.raises(BreakingSchemaError):
            run_silver_transform_and_dq(
                conn,
                settings,
                bronze_override=[
                    {
                        "ingestion_id": "1",
                        "pipeline_run_id": "2",
                        "source_name": "OSM_OVERPASS_GEOFABRIK",
                        "source_record_id": "bad",
                        "province_code": "48",
                        "raw_payload_json": "{}",
                        "collected_at": datetime.now(timezone.utc),
                        "payload_checksum": "chk",
                        "latitude": "NOT_A_DOUBLE",
                    }
                ],
            )

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int FROM destinations")
            assert cur.fetchone()[0] == gold_count_before

        # TC-DE-003 & TC-DE-004: 2 duplicate POIs within 45m (OSM + Wikidata) + 2 invalid outside VN bbox
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        synthetic_bronze = [
            {
                "ingestion_id": str(uuid.uuid4()),
                "pipeline_run_id": str(uuid.uuid4()),
                "source_name": "OSM_OVERPASS_GEOFABRIK",
                "source_record_id": "dedup-osm-1",
                "province_code": "48",
                "raw_name": "Ngũ Hành Sơn",
                "latitude": 16.0030,
                "longitude": 108.2630,
                "raw_payload_json": json.dumps({"category": "MOUNTAIN", "name": "Ngũ Hành Sơn"}),
                "source_updated_at": now,
                "collected_at": now,
                "payload_checksum": uuid.uuid4().hex,
            },
            {
                "ingestion_id": str(uuid.uuid4()),
                "pipeline_run_id": str(uuid.uuid4()),
                "source_name": "WIKIDATA_WIKIPEDIA",
                "source_record_id": "Q1984312",
                "province_code": "48",
                "raw_name": "Núi Ngũ Hành Sơn",
                "latitude": 16.0033,
                "longitude": 108.2632,
                "raw_payload_json": json.dumps({"category": "MOUNTAIN", "verified": True}),
                "source_updated_at": now,
                "collected_at": now,
                "payload_checksum": uuid.uuid4().hex,
            },
            # 2 invalid coordinates outside Vietnam bbox -> Quarantine
            {
                "ingestion_id": str(uuid.uuid4()),
                "pipeline_run_id": str(uuid.uuid4()),
                "source_name": "OSM_OVERPASS_GEOFABRIK",
                "source_record_id": "bad-coord-1",
                "province_code": "48",
                "raw_name": "Outside North",
                "latitude": 35.0,
                "longitude": 108.2,
                "raw_payload_json": json.dumps({"province_code": "48"}),
                "source_updated_at": now,
                "collected_at": now,
                "payload_checksum": uuid.uuid4().hex,
            },
            {
                "ingestion_id": str(uuid.uuid4()),
                "pipeline_run_id": str(uuid.uuid4()),
                "source_name": "OSM_OVERPASS_GEOFABRIK",
                "source_record_id": "bad-coord-2",
                "province_code": "48",
                "raw_name": "Outside West",
                "latitude": 16.0,
                "longitude": 90.0,
                "raw_payload_json": json.dumps({"province_code": "48"}),
                "source_updated_at": now,
                "collected_at": now,
                "payload_checksum": uuid.uuid4().hex,
            },
        ]
        # A 50% invalid fixture must now fail the real 30% batch gate.
        with pytest.raises(ValueError, match="failure ratio"):
            run_silver_transform_and_dq(conn, settings, bronze_override=synthetic_bronze)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int FROM destinations")
            assert cur.fetchone()[0] == gold_count_before

        # Manual/bootstrap paths cannot bypass the tested-release gate.
        with pytest.raises(ReleaseValidationError, match="Approved Silver"):
            run_dbt_gold_marts(conn, settings)
        with pytest.raises(TypeError):
            sync_gold_to_postgis(conn, settings, silver_override=[], aliases_override=[], mappings_override=[])

        # Build from real committed Bronze, carry exact DQ/schema evidence and publish that release.
        silver_result = run_silver_transform_and_dq(conn, settings)
        release = run_dbt_gold_marts(conn, settings,
            source_snapshots=silver_result["source_snapshots"], silver_snapshots=silver_result["silver_snapshots"],
            dq_evidence=silver_result["dq_evidence"], schema_evidence=silver_result["schema_evidence"])
        assert release["dbt_status"] == "PASSED"
        snapshot_id = release["gold_snapshots"]["gold.dim_destination"]
        previous = read_table_rows(catalog, "gold.dim_destination", snapshot_id=snapshot_id)
        assert previous and all(row["canonical_name"] for row in previous)
        sync_gold_to_postgis(conn, settings, release_id=release["release_id"])
        assert read_table_rows(catalog, "gold.dim_destination", snapshot_id=snapshot_id) == previous



def test_tc_de_007_008_tc_nat_003_live_api() -> None:
    api_base = os.getenv("API_BASE_URL", "http://localhost:8000")
    admin_pw = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "TripMindAdmin2026!")

    with httpx.Client(base_url=api_base, timeout=10.0) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200

        # Login Admin
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@tripmind.vn", "password": admin_pw},
        )
        assert login_res.status_code == 200
        jwt_token = login_res.json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {jwt_token}"}

        # Create B2B Key with rate_limit_rpm=3 -> hit 429 on 4th call -> revoke -> immediate 401
        key_res = client.post(
            "/api/v1/b2b/api-keys",
            headers=admin_headers,
            json={"client_name": "TestPartner", "tier": "STANDARD", "rate_limit_rpm": 3},
        )
        assert key_res.status_code == 201
        key_id = key_res.json()["id"]
        raw_key = key_res.json()["api_key"]

        for _ in range(3):
            r = client.get("/api/v1/destinations?admin_unit=Quảng Nam", headers={"X-API-Key": raw_key})
            assert r.status_code == 200
            assert r.json()["total"] >= 1

        rl_res = client.get("/api/v1/destinations", headers={"X-API-Key": raw_key})
        assert rl_res.status_code == 429
        assert rl_res.json()["error_code"] == "RATE_LIMIT_EXCEEDED"

        assert client.delete(f"/api/v1/b2b/api-keys/{key_id}", headers=admin_headers).status_code == 204
        revoked_res = client.get("/api/v1/destinations", headers={"X-API-Key": raw_key})
        assert revoked_res.status_code == 401

        # Spatial nearby query (TC-NAT-003)
        nearby = client.get("/api/v1/destinations/nearby?lat=16.0592&lng=108.2468&radius_km=5")
        assert nearby.status_code == 200
        assert nearby.json()["total"] >= 1

        # 34-province coverage scorecard
        cov = client.get("/api/v1/analytics/coverage", headers=admin_headers)
        assert cov.status_code == 200
        assert cov.json()["province_count"] == 34

        # Thin AI Demo (T025/TC-DE-008: works when Valhalla is offline, without falsely certifying fallback as grounded)
        plan = client.post(
            "/api/v1/demo/agent/plan",
            headers=admin_headers,
            json={"prompt": "Lên lịch trình tham quan Đà Nẵng", "transport_mode": "CAR"},
        )
        assert plan.status_code == 200
        plan_body = plan.json()
        assert len(plan_body["stops"]) >= 1
        if plan_body.get("routing_status") == "OK":
            assert plan_body["grounded_100_pct"] is True
        else:
            assert plan_body["grounded_100_pct"] is False
