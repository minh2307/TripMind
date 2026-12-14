"""Full dataset membership, including absence, controls administrative SCD2 intervals."""

from datetime import date, datetime

from pyiceberg.catalog.sql import SqlCatalog

from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, overwrite_table_rows
from pipelines.tripmind_de.pinned_admin import pinned_admin_rows


def test_replaced_code_retires_at_next_full_release_and_old_snapshot_remains_current(tmp_path):
    catalog = SqlCatalog("admin", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    catalog.create_namespace("bronze")
    schema, spec = TABLE_DEFINITIONS["bronze.raw_admin_units_vn"]
    catalog.create_table("bronze.raw_admin_units_vn", schema=schema, partition_spec=spec)
    def row(code, version, effective):
        return {"unit_code": code, "name": code, "version": version, "effective_from": effective,
                "level_type": "PROVINCE_CITY" if code == "48" else "COMMUNE_WARD_SPECIAL",
                "sub_type": "MUNICIPALITY" if code == "48" else "WARD", "parent_code": None if code == "48" else "48",
                "geometry_geojson": None, "legacy_aliases": [], "collected_at": datetime(2026, 12, 12)}
    a = [row("48", "A", date(2026, 1, 1)), row("old", "A", date(2026, 1, 1))]
    b = [row("48", "B", date(2026, 2, 1)), row("new", "B", date(2026, 2, 1))]
    overwrite_table_rows(catalog, "bronze.raw_admin_units_vn", a)
    snapshot_a = catalog.load_table("bronze.raw_admin_units_vn").current_snapshot().snapshot_id
    overwrite_table_rows(catalog, "bronze.raw_admin_units_vn", a + b)
    snapshot_b = catalog.load_table("bronze.raw_admin_units_vn").current_snapshot().snapshot_id
    class Identities:
        def cursor(self): return self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def execute(self, *args): pass
        def fetchall(self):
            return [("48", "A", "province-a"), ("old", "A", "old-a"),
                    ("48", "B", "province-b"), ("new", "B", "new-b")]
    latest = pinned_admin_rows(Identities(), catalog, snapshot_b)
    assert {(r["unit_code"], r["version"]) for r in latest if r["is_current"]} == {("48", "B"), ("new", "B")}
    assert all(r["effective_to"] == date(2026, 2, 1) for r in latest if r["version"] == "A")
    historical = pinned_admin_rows(Identities(), catalog, snapshot_a)
    assert {r["unit_code"] for r in historical if r["is_current"]} == {"48", "old"}
    assert all(r["effective_to"] is None for r in historical)
