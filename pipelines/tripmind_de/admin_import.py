"""Join approved HDX geometry to pinned NSO-reference inventory by exact scoped names."""

from __future__ import annotations

import json
import unicodedata
from collections import defaultdict
from pathlib import Path

from pipelines.tripmind_de.text_utils import normalize_vi_text


def _name(value, full_name=True):
    value = " ".join(unicodedata.normalize("NFC", value).casefold().replace("’", "'").split())
    prefixes = ("thành phố ", "tỉnh ", "tp. ", "tp ", "phường ", "xã ", "đặc khu ") if full_name else ("tp. ", "tp ")
    for prefix in prefixes:
        if value.startswith(prefix):
            return value[len(prefix) :]
    return value


def match_hdx_geometry(units, features, level, parent_map=None):
    """Prefer accented names; permit only unique accent-folded exact matches within a parent."""
    index = defaultdict(list)
    fallback = defaultdict(list)
    for unit in units:
        key = (unit.get("parent_code"), _name(unit["name"]))
        index[key].append(unit)
        fallback[(key[0], normalize_vi_text(key[1]))].append(unit)
    matched, exceptions = set(), []
    for feature in features:
        props, geometry = feature["properties"], feature.get("geometry")
        pcode = props[f"adm{level}_pcode"]
        parent = (parent_map or {}).get(props.get("adm1_pcode")) if level == 2 else None
        key = (parent, _name(props[f"adm{level}_name"], full_name=False))
        candidates = index.get(key, [])
        if not candidates:
            candidates = fallback.get((key[0], normalize_vi_text(key[1])), [])
        if len(candidates) != 1 or not geometry or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
            exceptions.append(
                {
                    "source_pcode": pcode,
                    "source_name": props[f"adm{level}_name"],
                    "reason": "ambiguous_or_unmapped_identity" if len(candidates) != 1 else "missing_geometry",
                }
            )
            continue
        unit = candidates[0]
        if unit["unit_code"] in matched:
            # Keep duplicated source identity out of publication rather than choosing a polygon.
            raise ValueError(f'Duplicate HDX geometry identity: {unit["unit_code"]}')
        unit["geometry_geojson"] = geometry
        unit["geometry_source_pcode"] = pcode
        matched.add(unit["unit_code"])
    return {
        unit["geometry_source_pcode"]: unit["unit_code"] for unit in units if "geometry_source_pcode" in unit
    }, exceptions


def build_admin_dataset(inventory, admin1, admin2, history=None, legacy=None):
    if len(inventory) != 34 or sum(len(p["Wards"]) for p in inventory) != 3321:
        raise ValueError("Pinned v5.2.0 inventory must contain 34 provinces / 3321 communes")
    old_names = {}
    for province in history or []:
        for district in province.get("District") or []:
            for ward in district.get("Ward") or []:
                old_names[ward["Code"]] = ward["FullName"]
    legacy_provinces = {
        normalize_vi_text(_name(p["name"])): p.get("legacy_aliases", []) for p in (legacy or {}).get("provinces", [])
    }
    provinces, communes = [], []
    for province in inventory:
        provinces.append(
            {
                "unit_code": province["Code"],
                "name": province["FullName"],
                "sub_type": "MUNICIPALITY" if province["FullName"].startswith("Thành phố") else "PROVINCE",
                "legacy_aliases": legacy_provinces.get(normalize_vi_text(_name(province["FullName"])), []),
            }
        )
        for ward in province["Wards"]:
            name = ward["FullName"]
            subtype = (
                "WARD" if name.startswith("Phường") else "SPECIAL_ZONE" if name.startswith("Đặc khu") else "COMMUNE"
            )
            communes.append(
                {
                    "unit_code": ward["Code"],
                    "name": name,
                    "sub_type": subtype,
                    "parent_code": province["Code"],
                    "legacy_aliases": [old_names[ward["Code"]]] if ward["Code"] in old_names else [],
                }
            )
    parent_map, excluded1 = match_hdx_geometry(provinces, admin1, 1)
    _, excluded2 = match_hdx_geometry(communes, admin2, 2, parent_map)
    missing = [
        {
            "unit_code": u["unit_code"],
            "name": u["name"],
            "parent_code": u.get("parent_code"),
            "reason": "MISSING_APPROVED_GEOMETRY",
        }
        for u in provinces + communes
        if not u.get("geometry_geojson")
    ]
    data = {
        "version": "2026.09.20-hdx01-nso5.2",
        "legal_reference": "388/NQ-UBTVQH16;HDX-COD01",
        "effective_from": "2026-09-20",
        "provinces": provinces,
        "communes": communes,
    }
    report = {
        "inventory_provinces": len(provinces),
        "inventory_communes": len(communes),
        "hdx_admin1_features": len(admin1),
        "hdx_admin2_features": len(admin2),
        "matched_province_geometries": len(parent_map),
        "matched_commune_geometries": sum(bool(u.get("geometry_geojson")) for u in communes),
        "missing_geometry": missing,
        "quarantined_source_features": excluded1 + excluded2,
    }
    return data, report


def read_json(path):
    import gzip

    opener = gzip.open if Path(path).suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)
