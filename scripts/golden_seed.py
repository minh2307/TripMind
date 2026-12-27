"""Build an offline Golden Seed candidate inventory from approved OSM captures."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from pipelines.tripmind_de.admin_geometry import resolve_admin_geometry
from pipelines.tripmind_de.admin_units_sync import load_admin_units_dataset
from pipelines.tripmind_de.attribute_parser import parse_destination_attributes, parse_opening_hours
from pipelines.tripmind_de.contracts import load_source_contracts
from pipelines.tripmind_de.duckdb_spatial import connect_spatial
from pipelines.tripmind_de.province_crawl import SOURCE, save_json
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import _cluster_candidates, _infer_category, newest_source_rows
from pipelines.tripmind_de.text_utils import compute_payload_checksum, destination_name, haversine_meters

# Curation scopes use current admin codes. City-wide captures already use the approved province polygons.
HOTSPOTS = (
    ("da-nang-hoi-an", "Đà Nẵng–Hội An", "48", (150, 200), (
        "20194", "20197", "20200", "20209", "20242", "20257", "20260", "20263", "20275", "20285",
        "20305", "20308", "20314", "20320", "20332", "20401", "20410", "20413", "20434",
    )),
    ("ha-noi", "Hà Nội", "01", (150, 200), ()),
    ("da-lat", "Đà Lạt", "68", (120, 150), ("24778", "24781", "24787", "24805", "24846")),
    ("ho-chi-minh", "TP.HCM mở rộng", "79", (150, 200), ()),
    ("phu-quoc", "Phú Quốc", "91", (100, 120), ("31078",)),
)
ATTRIBUTE_TAGS = ("opening_hours", "check_date:opening_hours", "fee", "charge", "fee:conditional", "charge:conditional")
FIELDS = ("opening_hours_raw", "ticket_price_vnd")


def priority(poi):
    hours, price = (poi[field] is not None for field in FIELDS)
    return (not (hours and price), not price, not hours, poi["category"] == "FOOD")


def apply_osm_updates(rows, updates):
    updated_rows = []
    for row in rows:
        revision = updates.get(row["source_record_id"])
        if revision is None:
            updated_rows.append(row)
            continue
        if revision["action"] == "delete":
            continue
        payload = row["raw_payload"]
        tags = revision["attribute_tags"]
        if revision["action"] != "modify" or revision["version"] <= payload["version"] or set(tags) - set(ATTRIBUTE_TAGS):
            raise ValueError(f"Invalid OSM revision for {row['source_record_id']}")
        unchanged_tags = {key: value for key, value in payload["tags"].items() if key not in ATTRIBUTE_TAGS}
        updated_rows.append({
            **row,
            "source_updated_at": revision["updated_at"],
            "raw_payload": {**payload, "version": revision["version"], "tags": {**unchanged_tags, **tags}},
            "osm_update_sequence": revision["sequence"],
            "location_source_version": payload["version"],
        })
    return updated_rows


def ticket_office_evidence(office, attraction, name):
    if office is None or office["province_code"] != attraction["province_code"]:
        return None, None
    payload = office["raw_payload"]
    tags = payload["tags"]
    distance = haversine_meters(
        office["latitude"], office["longitude"], attraction["latitude"], attraction["longitude"]
    )
    if tags.get("shop") != "ticket" or destination_name(office.get("raw_name"), payload) != name or distance > 25:
        return None, None
    evidence = {key: tags[key] for key in ATTRIBUTE_TAGS if key in tags}
    _, price = parse_destination_attributes({"tags": evidence})
    if tags.get("fee") != "yes" or not price:
        return None, None
    record_id = office["source_record_id"]
    version = payload["version"]
    return price, {
        "source_record_id": record_id,
        "source_updated_at": office["source_updated_at"],
        "source_version": version,
        "source_url": f"https://www.openstreetmap.org/{record_id}/history/{version}",
        "attribute_tags": evidence,
    }


def select_pois(rows, limit):
    if any(row["source_name"] != SOURCE for row in rows):
        raise ValueError("Golden Seed curation only accepts approved OSM capture rows")
    checked = [
        {**row, "payload_checksum": compute_payload_checksum(row["raw_payload"])}
        for row in rows
    ]
    newest = newest_source_rows(checked)
    offices = [row for row in newest if "ticket_for" in row]
    offices_by_poi = {row["ticket_for"]: row for row in offices}
    if len(offices) != len(offices_by_poi):
        raise ValueError("Multiple OSM ticket offices mapped to the same attraction")
    candidates = []
    for row in newest:
        if "ticket_for" in row:
            continue
        payload = row["raw_payload"]
        name = destination_name(row.get("raw_name"), payload)
        tags = payload["tags"]
        if not name or tags.get("access") in {"no", "private"} or any(
            tags.get(key) == "yes" for key in ("disused", "abandoned", "demolished")
        ):
            continue
        evidence = {key: tags[key] for key in ATTRIBUTE_TAGS if key in tags}
        hours, price = parse_destination_attributes({"tags": evidence})
        if evidence.get("fee") not in {None, "yes", "no"}:
            price = None
        ticket_source = None
        if evidence.get("fee") == "yes" and not evidence.keys() & {"charge", "fee:conditional", "charge:conditional"}:
            price, ticket_source = ticket_office_evidence(offices_by_poi.get(row["source_record_id"]), row, name)
        if hours is None and (raw := evidence.get("opening_hours")):
            clocks = re.sub(r"(?<![\d:])([0-9]{1,2})h\b", r"\1:00", raw)
            clocks = re.sub(r"(?<![\d:])([0-9]):(?=[0-9]{2}(?![0-9:]))", r"0\1:", clocks)
            hours = parse_opening_hours(re.sub(r"(?<=\d)\s*-\s*(?=\d{2}:)", "-", clocks))
        record_id, version = row["source_record_id"], payload["version"]
        candidates.append({
            "source_name": SOURCE,
            "source_record_id": record_id,
            "source_updated_at": row["source_updated_at"],
            "source_version": version,
            "source_url": f"https://www.openstreetmap.org/{record_id}/history/{version}",
            "province_code": row["province_code"],
            "raw_name": name,
            "name_is_placeholder": False,
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "category": _infer_category(payload),
            "opening_hours_raw": hours["raw"] if hours else None,
            "ticket_price_vnd": price,
            "attribute_tags": evidence,
            **({"ticket_price_source": ticket_source} if ticket_source else {}),
            **{key: row[key] for key in ("osm_update_sequence", "location_source_version") if key in row},
        })

    pois = []
    for cluster in _cluster_candidates(candidates, {}):
        representative = min(cluster, key=priority).copy()
        representative.pop("name_is_placeholder")
        for field in FIELDS:
            values = {row[field] for row in cluster if row[field] is not None}
            if len(values) > 1:
                representative[field] = None
                if field == "ticket_price_vnd":
                    representative.pop("ticket_price_source", None)
                representative.setdefault("conflicting_evidence", {})[field] = [
                    (row.get("ticket_price_source", row) if field == "ticket_price_vnd" else row)["source_url"]
                    for row in cluster if row[field] is not None
                ]
        pois.append(representative)
    return sorted(pois, key=priority)[:limit]


def in_hotspot(spatial, area, row):
    try:
        return resolve_admin_geometry(spatial, area, row["longitude"], row["latitude"]) is not None
    except ValueError:
        # A point shared by multiple polygons needs manual review.
        return False


def build_seed(captures):
    settings = get_pipeline_settings()
    contract = load_source_contracts(settings)[SOURCE]
    if contract["status"] != "active" or contract["source"]["tos_approved"] is not True:
        raise ValueError("Golden Seed source requires active ToS approval")
    extract = json.loads((captures / "extract.json").read_text())
    prepared = json.loads((captures / "prepared.json").read_text())
    if extract["checksum_verified"] is not True or extract["sha256"] != prepared["extract_sha256"]:
        raise ValueError("Golden Seed captures require a verified, matching Geofabrik extract")
    admin = load_admin_units_dataset(settings=settings)
    communes = {u["unit_code"]: u for u in admin["communes"]}
    curation = json.loads((settings.repo_root / "pipelines/data/golden_seed_curation_v1.json").read_text())
    if curation["osm_extract_sha256"] != extract["sha256"]:
        raise ValueError("Golden Seed curation belongs to a different OSM extract")
    revisions = curation["osm_updates"]
    seed = {
        "version": 1,
        "status": "CURATION_REQUIRED",
        "guide_status": curation["guide_status"],
        "guide_gold_review": curation["guide_gold_review"],
        "source": {
            "name": SOURCE,
            "contract": contract["id"],
            "license": contract["source"]["license_type"],
            "license_url": "https://www.openstreetmap.org/copyright",
            "attribution": "© OpenStreetMap contributors; extract by Geofabrik",
            "extract_url": extract["url"],
            "extract_sha256": extract["sha256"],
            "updates": {key: value for key, value in revisions.items() if key != "records"},
        },
        "boundary": {
            "dataset_version": admin["version"],
            "capture_snapshot_id": prepared["admin_snapshot_id"],
            **admin["provenance"]["geometry"],
        },
        "hotspots": {},
    }
    with connect_spatial(settings) as spatial:
        for slug, name, province, target, codes in HOTSPOTS:
            raw = (captures / f"records-{province}.json").read_bytes()
            checksum = hashlib.sha256(raw).hexdigest()
            if checksum != prepared["provinces"][province]["sha256"]:
                raise ValueError(f"Golden Seed capture checksum mismatch for {province}")
            rows = json.loads(raw)
            if any(row["province_code"] != province for row in rows):
                raise ValueError(f"Wrong province in capture for {province}")
            rows.extend(row for row in curation["osm_additions"] if row["province_code"] == province)
            rows = apply_osm_updates(rows, revisions["records"])
            if codes:
                area = [communes[code] for code in codes]
                if any(u["parent_code"] != province or not u.get("geometry_geojson") for u in area):
                    raise ValueError(f"Missing approved commune geometry for {slug}")
                area = [{**u, "geometry_geojson": json.dumps(u["geometry_geojson"])} for u in area]
                rows = [row for row in rows if in_hotspot(spatial, area, row)]
            pois = select_pois(
                [row for row in rows if row["source_record_id"] not in curation["excluded_osm_records"]], target[0]
            )
            drafts = curation["guide_drafts"][slug]
            selected_ids = {poi["source_record_id"] for poi in pois}
            if not 2 <= len(drafts) <= 3 or any(
                not 2 <= len(set(draft["osm_stops"])) == len(draft["osm_stops"])
                or not selected_ids.issuperset(draft["osm_stops"])
                for draft in drafts
            ):
                raise ValueError(f"Guide draft stops must refer to distinct selected POIs in {slug}")
            seed["hotspots"][slug] = {
                "name": name,
                "province_code": province,
                "commune_codes": list(codes),
                "capture_sha256": checksum,
                "target": list(target),
                "scoped_records": len(rows),
                "count": len(pois),
                "missing_hours": sum(poi["opening_hours_raw"] is None for poi in pois),
                "missing_price": sum(poi["ticket_price_vnd"] is None for poi in pois),
                "has_both": sum(all(poi[field] is not None for field in FIELDS) for poi in pois),
                "guide_drafts": drafts,
                "pois": pois,
            }
    return seed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, default=Path(".data/province-crawl"))
    parser.add_argument("--output", type=Path, default=Path("pipelines/data/golden_seed_v1.json"))
    args = parser.parse_args()
    seed = build_seed(args.captures)
    save_json(args.output, seed)
    print(json.dumps({
        "status": seed["status"],
        "hotspots": {
            key: {k: row[k] for k in ("count", "missing_hours", "missing_price", "has_both")}
            for key, row in seed["hotspots"].items()
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
