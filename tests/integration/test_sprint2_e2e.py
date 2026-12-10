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
from pipelines.tripmind_de.gold_serving_sync import VolumeAnomalyError, sync_gold_to_postgis
from pipelines.tripmind_de.kafka_microbatch import consume_kafka_microbatch, process_kafka_messages
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 with live Docker stack to execute E2E DE tests",
)


def test_tc_nat_001_002_34_provinces_and_scd2_evolution() -> None:
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        dataset = load_admin_units_dataset(settings=settings)
        res = sync_admin_units(conn, settings, dataset=dataset, sync_iceberg=True)
        assert res["provinces_count"] == 34

        # Simulate v2 administrative update on province 48 (SCD Type 2)
        v2_dataset = json.loads(json.dumps(dataset))
        v2_dataset["version"] = "2026.01.01-v2-test"
        v2_dataset["effective_from"] = "2026-01-01"
        sync_admin_units(conn, settings, dataset=v2_dataset, sync_iceberg=True)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*)::int FROM administrative_units WHERE unit_code = '48' AND level_type = 'PROVINCE_CITY'"
            )
            versions_count = cur.fetchone()[0]
            assert versions_count >= 2

            cur.execute(
                """
                SELECT au.unit_code, au.name
                FROM administrative_units au
                JOIN administrative_unit_aliases aua ON aua.administrative_unit_id = au.id
                WHERE au.is_current = TRUE AND aua.normalized_alias = 'quang nam'
                """
            )
            mapped = cur.fetchone()
            assert mapped is not None and mapped[0] == "48"

        # Restore v1 cleanly as current for remaining tests
        sync_admin_units(conn, settings, dataset=dataset, sync_iceberg=True)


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

    res = consume_kafka_microbatch(settings, group_id=f"test-grp-{uuid.uuid4().hex[:6]}", max_records=100, poll_timeout_ms=4000)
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
        # Run full Silver over seed + verify dedup & quarantine
        res_silver = run_silver_transform_and_dq(conn, settings, bronze_override=synthetic_bronze)
        assert res_silver["quarantined_count"] == 2
        assert res_silver["silver_destinations"] == 1
        assert res_silver["source_mappings_count"] == 2

        # Run dbt Gold Marts (TC-DE-005) & check Iceberg Time Travel snapshot
        dbt_res1 = run_dbt_gold_marts(conn, settings)
        assert dbt_res1["dbt_status"] == "PASSED"
        gold_tbl = catalog.load_table("gold.dim_destination")
        snaps = list(gold_tbl.snapshots())
        assert len(snaps) >= 1
        prev_snap_id = snaps[0].snapshot_id
        prev_rows = read_table_rows(catalog, "gold.dim_destination", snapshot_id=prev_snap_id)
        assert isinstance(prev_rows, list)

        # TC-DE-006: Volume Anomaly Protection (> 20% drop in province 48 blocks PostGIS sync)
        # First ensure province 48 has >= 2 POIs in PostGIS from seed
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int FROM destinations WHERE province_code = '48'")
            dn_cnt = cur.fetchone()[0]
        if dn_cnt >= 2:
            with pytest.raises(VolumeAnomalyError):
                sync_gold_to_postgis(conn, settings, silver_override=[], aliases_override=[], mappings_override=[])
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*)::int FROM system_alerts WHERE alert_code = 'VOLUME_ANOMALY' AND resolved = FALSE"
                )
                assert cur.fetchone()[0] >= 1

        # Re-run full Silver & Gold from Bronze Iceberg to leave DB in clean national state
        run_silver_transform_and_dq(conn, settings)
        run_dbt_gold_marts(conn, settings)
        sync_gold_to_postgis(conn, settings)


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

        # Thin AI Demo (TC-DE-008: works even when Valhalla is offline using fallback, 100% grounded)
        plan = client.post(
            "/api/v1/demo/agent/plan",
            headers=admin_headers,
            json={"prompt": "Lên lịch trình tham quan Đà Nẵng", "transport_mode": "CAR"},
        )
        assert plan.status_code == 200
        assert plan.json()["grounded_100_pct"] is True
        assert len(plan.json()["stops"]) >= 1
