"""Opt-in real PostgreSQL source/SCD2 regression checks in an isolated fresh schema."""

from __future__ import annotations
import copy
import json
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from pipelines.tripmind_de import admin_units_sync as admin
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    not os.getenv("PHASE2_SOURCE_TEST_DSN"), reason="Dedicated disposable PostgreSQL required"
)


@pytest.fixture
def conn():
    with psycopg.connect(os.environ["PHASE2_SOURCE_TEST_DSN"]) as c:
        schema = "phase2_sources_" + uuid.uuid4().hex[:12]
        c.execute("CREATE EXTENSION IF NOT EXISTS postgis SCHEMA public")
        c.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public")
        c.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto SCHEMA public")
        c.execute(f"CREATE SCHEMA {schema}")
        c.execute(f"SET search_path TO {schema},public")
        ddl = Path("sql/postgis/03_operational_postgis_schema.sql").read_text()
        c.execute(ddl[: ddl.index("-- 5. APP-4")])
        c.execute(
            "INSERT INTO data_sources(source_name,license_type,tos_approved,is_active,rate_limit_rpm) VALUES ('GSO_GADM_VN','CC-BY-IGO-3.0_AND_MIT',TRUE,TRUE,30)"
        )
        c.commit()
        yield c


def test_bronze_failure_preserves_serving_and_immutable_scd2_aliases(conn, monkeypatch, tmp_path):
    from pyiceberg.catalog.sql import SqlCatalog
    from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS

    catalog = SqlCatalog("admin", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    catalog.create_namespace("bronze")
    schema, spec = TABLE_DEFINITIONS["bronze.raw_admin_units_vn"]
    catalog.create_table("bronze.raw_admin_units_vn", schema=schema, partition_spec=spec)
    monkeypatch.setattr(admin, "get_iceberg_catalog", lambda _: catalog)
    original_append = admin.append_idempotent
    data = admin.load_admin_units_dataset(Path("pipelines/data/admin_units_vn_2025.json"))
    admin.sync_admin_units(conn, get_pipeline_settings(), data)
    modified = copy.deepcopy(data)
    modified["version"] = "2026.10-v2"
    modified["effective_from"] = "2026-10-01"
    old_name = modified["communes"][0]["name"]
    modified["communes"][0]["name"] = "Phường đổi tên"
    monkeypatch.setattr(
        admin, "append_idempotent", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("injected Bronze failure"))
    )
    with pytest.raises(RuntimeError, match="Bronze"):
        admin.sync_admin_units(conn, get_pipeline_settings(), modified)
    assert (
        conn.execute("SELECT count(*) FROM administrative_units WHERE version=%s", (modified["version"],)).fetchone()[0]
        == 0
    )
    monkeypatch.setattr(admin, "append_idempotent", original_append)
    admin.sync_admin_units(conn, get_pipeline_settings(), modified)
    code = modified["communes"][0]["unit_code"]
    history = conn.execute(
        "SELECT name,effective_from,effective_to,is_current FROM administrative_units WHERE unit_code=%s ORDER BY effective_from",
        (code,),
    ).fetchall()
    assert len(history) == 2 and history[0][2] == history[1][1] and not history[0][3] and history[1][3]
    aliases = conn.execute(
        "SELECT a.alias_name FROM administrative_unit_aliases a JOIN administrative_units u ON u.id=a.administrative_unit_id WHERE u.unit_code=%s AND u.is_current",
        (code,),
    ).fetchall()
    assert old_name in {x[0] for x in aliases} and "Phường đổi tên" in {x[0] for x in aliases}
    mutated = copy.deepcopy(modified)
    mutated["communes"][0]["name"] = "same version different content"
    with pytest.raises(ValueError, match="different content"):
        admin.sync_admin_units(conn, get_pipeline_settings(), mutated)


def test_100_plus_5_incremental_replay_failure_and_concurrent_idempotency(conn, tmp_path, monkeypatch):
    import concurrent.futures
    from pyiceberg.catalog.sql import SqlCatalog
    from pipelines.tripmind_de import bronze_ingestion as bronze
    from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, read_table_rows

    cat = SqlCatalog("sources", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    cat.create_namespace("bronze")
    schema, spec = TABLE_DEFINITIONS["bronze.raw_poi_events"]
    cat.create_table("bronze.raw_poi_events", schema=schema, partition_spec=spec)
    monkeypatch.setattr(bronze, "get_iceberg_catalog", lambda _: cat)
    conn.execute(
        "INSERT INTO data_sources(source_name,license_type,tos_approved,is_active,rate_limit_rpm) VALUES ('WIKIDATA_WIKIPEDIA','CC0-1.0',TRUE,TRUE,240)"
    )
    conn.commit()

    def records(count, date):
        return [
            {
                "source_record_id": f"Q{i+1}",
                "province_code": "48",
                "raw_name": f"POI{i}",
                "source_updated_at": date,
                "latitude": 16.05,
                "longitude": 108.2,
                "raw_payload": {"revision": date, "snapshot_at": str(uuid.uuid4())},
            }
            for i in range(count)
        ]

    def ingest(c, rows, replay=False):
        return bronze.ingest_bronze_batch(c, get_pipeline_settings(), "WIKIDATA_WIKIPEDIA", rows, "48", replay)

    first = records(100, "2026-01-01T00:00:00Z")
    second = records(5, "2026-02-01T00:00:00Z")
    first_result = ingest(conn, first)
    assert first_result["records_inserted_iceberg"] == 100
    assert ingest(conn, second)["records_inserted_iceberg"] == 5
    assert ingest(conn, first + second, True)["records_inserted_iceberg"] == 0
    source_id = conn.execute("SELECT id::text FROM data_sources WHERE source_name='WIKIDATA_WIKIPEDIA'").fetchone()[0]
    before = bronze.get_watermark(conn, source_id, "48")
    original = bronze.append_idempotent
    monkeypatch.setattr(
        bronze, "append_idempotent", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("injected write failure"))
    )
    with pytest.raises(RuntimeError):
        ingest(conn, records(1, "2026-03-01T00:00:00Z"))
    assert bronze.get_watermark(conn, source_id, "48") == before
    monkeypatch.setattr(bronze, "append_idempotent", original)
    target_schema = conn.execute("SELECT current_schema()").fetchone()[0]
    conn.commit()
    third = records(5, "2026-04-01T00:00:00Z")

    def concurrent_ingest(_):
        with psycopg.connect(os.environ["PHASE2_SOURCE_TEST_DSN"]) as c:
            c.execute(f"SET search_path TO {target_schema},public")
            c.commit()
            return ingest(c, third, True)["records_inserted_iceberg"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(concurrent_ingest, range(2))) == [0, 5]
    assert len(read_table_rows(cat, "bronze.raw_poi_events")) == 110
    from pipelines.tripmind_de import ingestion_job

    monkeypatch.setattr(ingestion_job, "get_iceberg_catalog", lambda _: cat)
    old_snapshot = cat.load_table("bronze.raw_poi_events").current_snapshot().snapshot_id
    backfill = ingestion_job.run_bronze_job(
        conn,
        get_pipeline_settings(),
        {
            "mode": "backfill",
            "source_name": "WIKIDATA_WIKIPEDIA",
            "province_code": "48",
            "start_date": "2026-01-01",
            "end_date": "2026-02-01",
            "source_snapshot_id": old_snapshot,
        },
    )
    assert backfill["records_selected"] == 100 and backfill["records_inserted_iceberg"] == 0
    assert backfill["source_snapshot_id"] == old_snapshot
    expected_ids = sorted(row["ingestion_id"] for row in read_table_rows(cat, "bronze.raw_poi_events")
                          if row["source_updated_at"].month == 1)
    assert backfill["source_filter"]["ingestion_ids"] == expected_ids
    assert len(read_table_rows(cat, "bronze.raw_poi_events")) == 110


@pytest.mark.parametrize("changed_field", ["name", "legal_reference"])
def test_committed_admin_version_survives_sql_failure_immutably(conn, monkeypatch, tmp_path, changed_field):
    from pyiceberg.catalog.sql import SqlCatalog
    from pyiceberg.schema import Schema
    from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, read_table_rows

    catalog = SqlCatalog("admin_retry", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    catalog.create_namespace("bronze")
    schema, spec = TABLE_DEFINITIONS["bronze.raw_admin_units_vn"]
    # Exercise the additive upgrade of an existing pre-checksum table too.
    legacy_schema = Schema(*(field for field in schema.fields if field.name != "dataset_checksum"))
    catalog.create_table("bronze.raw_admin_units_vn", schema=legacy_schema, partition_spec=spec)
    monkeypatch.setattr(admin, "get_iceberg_catalog", lambda _: catalog)
    settings = get_pipeline_settings()
    data = admin.load_admin_units_dataset(Path("pipelines/data/admin_units_vn_2025.json"))
    admin.sync_admin_units(conn, settings, data)
    candidate = copy.deepcopy(data)
    candidate.update(version="2026.11-retry", effective_from="2026-11-01")
    conn.execute("""CREATE FUNCTION fail_admin_publication() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF current_setting('tripmind.test_admin_fail', true) = 'on' THEN
                RAISE EXCEPTION 'injected SQL publication failure';
            END IF;
            RETURN NEW;
        END $$""")
    conn.execute("""CREATE TRIGGER fail_admin_publication BEFORE INSERT ON administrative_units
        FOR EACH ROW EXECUTE FUNCTION fail_admin_publication()""")
    conn.execute("SET tripmind.test_admin_fail TO 'on'")
    conn.commit()
    with pytest.raises(psycopg.Error, match="injected SQL publication failure"):
        admin.sync_admin_units(conn, settings, candidate)
    committed = [r for r in read_table_rows(catalog, "bronze.raw_admin_units_vn") if r["version"] == candidate["version"]]
    assert len(committed) == len(candidate["provinces"]) + len(candidate["communes"])
    assert {row["dataset_checksum"] for row in committed} == {admin.admin_dataset_checksum(candidate)}
    conn.execute("SET tripmind.test_admin_fail TO 'off'")
    conn.commit()
    mutated = copy.deepcopy(candidate)
    if changed_field == "name":
        mutated["communes"][0]["name"] = "Changed after failed serving publication"
    else:
        mutated["legal_reference"] += " changed"
    with pytest.raises(ValueError, match="different content"):
        admin.sync_admin_units(conn, settings, mutated)
    assert conn.execute("SELECT count(*) FROM administrative_units WHERE version=%s", (candidate["version"],)).fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM audit_logs WHERE action='ADMIN_DATASET_PUBLISHED' AND resource_id=%s", (candidate["version"],)).fetchone()[0] == 0
    first = admin.sync_admin_units(conn, settings, candidate)
    second = admin.sync_admin_units(conn, settings, candidate)
    assert first["iceberg_inserted"] == second["iceberg_inserted"] == 0
    assert second["upserted_units"] == second["upserted_aliases"] == 0
    assert conn.execute("SELECT count(*) FROM audit_logs WHERE action='ADMIN_DATASET_PUBLISHED' AND resource_id=%s", (candidate["version"],)).fetchone()[0] == 1
    audit = conn.execute("SELECT metadata_json FROM audit_logs WHERE action='ADMIN_DATASET_PUBLISHED' AND resource_id=%s", (candidate["version"],)).fetchone()[0]
    assert audit["checksum"] == admin.admin_dataset_checksum(candidate)


def test_legacy_committed_admin_rows_are_compared_before_publication(conn, monkeypatch, tmp_path):
    from pyiceberg.catalog.sql import SqlCatalog
    from pyiceberg.schema import Schema
    from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, append_idempotent

    catalog = SqlCatalog("legacy_admin", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    catalog.create_namespace("bronze")
    schema, spec = TABLE_DEFINITIONS["bronze.raw_admin_units_vn"]
    catalog.create_table("bronze.raw_admin_units_vn",
                         schema=Schema(*(f for f in schema.fields if f.name != "dataset_checksum")), partition_spec=spec)
    monkeypatch.setattr(admin, "get_iceberg_catalog", lambda _: catalog)
    data = admin.load_admin_units_dataset(Path("pipelines/data/admin_units_vn_2025.json"))
    data["provinces"][0]["geometry_geojson"] = {
        "type": "Polygon", "coordinates": [[[105, 20], [106, 20], [105, 21], [105, 20]]],
    }
    append_idempotent(catalog, "bronze.raw_admin_units_vn", admin.admin_bronze_rows(data), ("unit_code", "version"))
    data = json.loads(json.dumps(data, sort_keys=True))
    mutated = copy.deepcopy(data)
    mutated["communes"][0]["name"] = "Legacy committed version cannot change"
    with pytest.raises(ValueError, match="different content"):
        admin.sync_admin_units(conn, get_pipeline_settings(), mutated)
    assert conn.execute("SELECT count(*) FROM administrative_units").fetchone()[0] == 0
    result = admin.sync_admin_units(conn, get_pipeline_settings(), data)
    assert result["iceberg_inserted"] == 0 and result["upserted_units"] == 43
