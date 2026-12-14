"""Administrative publication uses supplied geometry and immutable dataset versions."""

import json
from pathlib import Path

import pytest

from pipelines.tripmind_de import admin_units_sync as admin


def dataset():
    return json.loads(Path("pipelines/data/admin_units_vn_2025.json").read_text())


def test_bbox_is_never_promoted_to_an_administrative_polygon():
    rows = admin.admin_bronze_rows(dataset())
    assert all(row["geometry_geojson"] is None for row in rows)


def test_real_polygon_survives_bronze_mapping():
    data = dataset()
    geom = {"type": "MultiPolygon", "coordinates": [[[[105, 20], [106, 20], [105, 21], [105, 20]]]]}
    data["provinces"][0]["geometry_geojson"] = geom
    assert json.loads(admin.admin_bronze_rows(data)[0]["geometry_geojson"]) == geom


def test_invalid_hierarchy_fails_before_any_side_effect():
    data = dataset()
    data["communes"][0]["parent_code"] = "missing"
    with pytest.raises(ValueError, match="parent"):
        admin.admin_bronze_rows(data)


def test_content_fingerprint_ignores_collection_time_but_detects_rename():
    data = dataset()
    first = admin.admin_dataset_checksum(data)
    assert first == admin.admin_dataset_checksum(json.loads(json.dumps(data)))
    data["communes"][0]["name"] += " renamed"
    assert first != admin.admin_dataset_checksum(data)


def test_geometry_crosswalk_rejects_ambiguous_or_unknown_identity():
    from pipelines.tripmind_de.admin_import import match_hdx_geometry

    units = [
        {"unit_code": "00001", "name": "Phường Trùng", "parent_code": "48"},
        {"unit_code": "00002", "name": "Xã Trùng", "parent_code": "48"},
    ]
    features = [
        {
            "properties": {"adm2_pcode": "HDX1", "adm2_name": "Trùng", "adm1_pcode": "P48"},
            "geometry": {"type": "MultiPolygon", "coordinates": []},
        }
    ]
    mapping, quarantine = match_hdx_geometry(units, features, 2, {"P48": "48"})
    assert mapping == {} and quarantine[0]["reason"] == "ambiguous_or_unmapped_identity"
    assert all("geometry_geojson" not in row for row in units)


def test_short_names_starting_with_phuong_or_xa_are_not_prefix_stripped():
    from pipelines.tripmind_de.admin_import import match_hdx_geometry

    units = [
        {"unit_code": "1", "name": "Phường Phượng Sơn", "parent_code": "48"},
        {"unit_code": "2", "name": "Xã Xa Dung", "parent_code": "48"},
    ]
    features = [
        {
            "properties": {"adm2_pcode": f"H{i}", "adm2_name": name, "adm1_pcode": "P48"},
            "geometry": {"type": "Polygon", "coordinates": [[[1, 1], [2, 1], [1, 2], [1, 1]]]},
        }
        for i, name in enumerate(["Phượng Sơn", "Xa Dung"])
    ]
    mapping, quarantine = match_hdx_geometry(units, features, 2, {"P48": "48"})
    assert len(mapping) == 2 and quarantine == []


def test_accent_distinct_communes_keep_distinct_geometry_identities():
    from pipelines.tripmind_de.admin_import import match_hdx_geometry

    units = [
        {"unit_code": "1", "name": "Xã Cẩm Giang", "parent_code": "31"},
        {"unit_code": "2", "name": "Xã Cẩm Giàng", "parent_code": "31"},
    ]
    features = [
        {
            "properties": {"adm2_pcode": f"H{i}", "adm2_name": name, "adm1_pcode": "P31"},
            "geometry": {"type": "Polygon", "coordinates": [[[i, 0], [i + 1, 0], [i, 1], [i, 0]]]},
        }
        for i, name in enumerate(["Cẩm Giang", "Cẩm Giàng"])
    ]
    mapping, quarantine = match_hdx_geometry(units, features, 2, {"P31": "31"})
    assert mapping == {"H0": "1", "H1": "2"} and quarantine == []


def test_serving_publication_cannot_bypass_bronze():
    with pytest.raises(ValueError, match="committed Bronze"):
        admin.sync_admin_units(None, None, dataset(), sync_iceberg=False)
