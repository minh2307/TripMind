"""Opt-in native predicates over the actual pinned national polygon asset."""

from __future__ import annotations
import json
import os

import pytest
from pipelines.tripmind_de.admin_geometry import resolve_admin_geometry
from pipelines.tripmind_de.admin_units_sync import load_admin_units_dataset
from pipelines.tripmind_de.duckdb_spatial import connect_spatial, point_in_geometry
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    not os.getenv("DUCKDB_EXTENSION_DIRECTORY"), reason="Pinned native DuckDB extensions required"
)


def test_approved_national_polygons_cover_hotspots_and_real_boundary():
    settings = get_pipeline_settings()
    data = load_admin_units_dataset(settings=settings)
    rows = [{**p, "geometry_geojson": json.dumps(p["geometry_geojson"])} for p in data["provinces"]]
    assert len(data["communes"]) == 3321 and len(rows) == 34
    assert sum(bool(c.get("geometry_geojson")) for c in data["communes"]) == 3317
    with connect_spatial(settings) as spatial:
        for longitude, latitude, code in [
            (108.22, 16.06, "48"),
            (105.8542, 21.0285, "01"),
            (103.965, 10.289, "91"),
            (106.7, 10.777, "79"),
            (108.4583, 11.9404, "68"),
        ]:
            resolved = resolve_admin_geometry(spatial, rows, longitude, latitude)
            assert resolved and resolved["unit_code"] == code
        assert resolve_admin_geometry(spatial, rows, 120, 30) is None
        # A real source vertex is covered even where an interior-only predicate would exclude it.
        geometry = data["provinces"][0]["geometry_geojson"]
        longitude, latitude = geometry["coordinates"][0][0][0][:2]
        assert point_in_geometry(spatial, longitude, latitude, json.dumps(geometry))
