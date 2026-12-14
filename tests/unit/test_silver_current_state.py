"""Current source state must win over richer history without changing POI identity."""

import json
import uuid
from datetime import datetime

import pytest
from pyiceberg.catalog.sql import SqlCatalog

from pipelines.tripmind_de import silver_transform_dq as job
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings

OSM = "OSM_OVERPASS_GEOFABRIK"
WIKI = "WIKIDATA_WIKIPEDIA"


class MetadataConnection:
    """Only SQL metadata is doubled; all Silver writes use real Iceberg snapshots."""
    def cursor(self):
        return self
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def execute(self, sql, params=()):
        self.sql = sql
    def fetchall(self):
        if "FROM data_sources" in self.sql:
            return [(OSM, "ODBL", True, True), (WIKI, "CC0", True, True)]
        if "SELECT unit_code, version" in self.sql:
            return [("48", "test", "0151c554-fa66-4e53-88b2-8635c34acd9a")]
        if "FROM administrative_units" in self.sql:
            return [("48", "0151c554-fa66-4e53-88b2-8635c34acd9a")]
        return []
    def commit(self):
        pass


@pytest.fixture
def silver(tmp_path, monkeypatch):
    cat = SqlCatalog("test", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    for ns in ("silver", "quarantine"):
        cat.create_namespace(ns)
    for name, (schema, spec) in TABLE_DEFINITIONS.items():
        if name.startswith(("silver.", "quarantine.")):
            cat.create_table(name, schema=schema, partition_spec=spec)
    monkeypatch.setattr(job, "get_iceberg_catalog", lambda _: cat)
    return cat


def bronze(name="Chùa Biển", source=OSM, record="node:1", day=1, lat=16.06, **payload):
    return {
        "ingestion_id": str(uuid.uuid4()), "pipeline_run_id": str(uuid.uuid4()),
        "source_name": source, "source_record_id": record, "province_code": "48",
        "raw_name": name, "latitude": lat, "longitude": 108.22,
        "raw_payload_json": json.dumps(payload), "source_updated_at": datetime(2026, 12, day),
        "collected_at": datetime(2026, 12, day), "payload_checksum": f"checksum-{day}",
    }


def run(cat, rows):
    job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), bronze_override=rows)
    return read_table_rows(cat, "silver.destinations")


def test_historical_english_only_name_passes_without_fabricated_attributes(silver):
    [row] = run(silver, [bronze(name=None, tags={"name:en": "Ganesa", "amenity": "restaurant"})])
    assert row["canonical_name"] == "Ganesa"
    assert row["estimated_ticket_price_vnd"] is None
    assert row["opening_hours_json"] is None
    assert row["verification_status"] != "VERIFIED"


def test_reviewed_unnamed_labels_do_not_merge_distinct_nearby_objects(silver):
    a = bronze(name="Quán cà phê chưa có tên – Xã A", record="node:1", name_is_placeholder=True)
    b = bronze(name="Quán cà phê chưa có tên – Xã A", record="node:2", lat=16.0601,
               name_is_placeholder=True)
    named = bronze(name="Quán cà phê chưa có tên – Xã A", record="node:3", lat=16.0602)
    rows = run(silver, [a, b, named])
    assert len(rows) == 3
    assert len({r["destination_id"] for r in rows}) == 3
    assert all(r["verification_status"] != "VERIFIED" for r in rows)


def test_newest_source_removes_old_hours_price_and_preserves_id_after_move(silver):
    old = bronze(opening_hours_raw="24/7", estimated_ticket_price_vnd=50000, description="Old description")
    [before] = run(silver, [old])
    new = bronze(name="Chùa Sóng Mới", day=2, lat=16.08, description="New description")
    [after] = run(silver, [new, old])
    assert after["destination_id"] == before["destination_id"]
    assert after["canonical_name"] == "Chùa Sóng Mới"
    assert after["latitude"] == 16.08
    assert after["opening_hours_json"] is None
    assert after["estimated_ticket_price_vnd"] is None
    assert after["description"] == "New description"
    aliases = read_table_rows(silver, "silver.destination_aliases")
    assert {row["alias_name"] for row in aliases} == {"Chùa Biển", "Chùa Sóng Mới"}
    [mapping] = read_table_rows(silver, "silver.destination_source_mappings")
    assert mapping["collected_at"] == datetime(2026, 12, 2)
    [replayed] = run(silver, [old, new])
    assert replayed["destination_id"] == before["destination_id"]


def test_two_sources_45m_keep_both_mappings_and_old_alias_after_incremental_read(silver):
    osm = bronze()
    [original] = run(silver, [osm])
    wiki = bronze(name="Chua Bien", source=WIKI, record="Q123", lat=16.0604, day=2,
                  description="Documented source description", opening_hours_raw="24/7")
    [merged] = run(silver, [wiki, osm])
    assert merged["destination_id"] == original["destination_id"]
    assert merged["description"] == "Documented source description"
    mappings = read_table_rows(silver, "silver.destination_source_mappings")
    assert {(row["source_name"], row["source_record_id"]) for row in mappings} == {(OSM, "node:1"), (WIKI, "Q123")}
    changed = bronze(name="Chùa Đại Dương", day=3, lat=16.09)
    # A contributor already linked to this POI moves >150m; retain its identity.
    [moved] = run(silver, [changed, wiki, osm])
    assert moved["destination_id"] == original["destination_id"]
    assert "Chùa Biển" in {row["alias_name"] for row in read_table_rows(silver, "silver.destination_aliases")}


def test_stable_id_does_not_depend_on_batch_order_or_primary_source_richness(silver):
    osm = bronze()
    wiki = bronze(name="Chua Bien", source=WIKI, record="Q123", lat=16.0604, day=2)
    [first] = run(silver, [wiki, osm])
    richer = {**osm, "source_updated_at": datetime(2026, 12, 3),
              "raw_payload_json": json.dumps({"opening_hours_raw": "24/7", "estimated_ticket_price_vnd": 0})}
    [second] = run(silver, [wiki, richer, osm])
    assert first["destination_id"] == second["destination_id"]
    assert second["estimated_ticket_price_vnd"] == 0
