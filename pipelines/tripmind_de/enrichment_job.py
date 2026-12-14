"""Frozen evidence collection for the existing-destination enrichment pilot."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.destination_enrichment import (
    OSM,
    WIKI,
    build_enriched_record,
    discovery_candidates,
    reconcile,
    select_targets,
    source_payload,
)
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.osm_connector import record_request
from pipelines.tripmind_de.province_crawl import save_json
from pipelines.tripmind_de.silver_transform_dq import newest_source_rows
from pipelines.tripmind_de.source_control import source_lock
from pipelines.tripmind_de.text_utils import compute_payload_checksum, haversine_meters
from pipelines.tripmind_de.wikidata_connector import WikidataConnector

# Business fields only: publication metadata legitimately changes on a national release.
BUSINESS_COLUMNS = """d.id::text, d.canonical_name, d.category,
    ST_Y(d.location::geometry) AS latitude, ST_X(d.location::geometry) AS longitude,
    d.province_code, d.administrative_unit_id::text, d.description, d.opening_hours_json,
    d.estimated_ticket_price_vnd, d.verification_status, d.data_quality_score,
    d.primary_source, d.primary_source_record_id, d.is_stale, a.name AS locality"""


def serving_baseline(conn):
    with conn.cursor() as cur:
        cur.execute(f"""SELECT {BUSINESS_COLUMNS} FROM destinations d
            JOIN administrative_units a ON a.id=d.administrative_unit_id
            WHERE d.serving_active ORDER BY d.id""")
        names = [column.name for column in cur.description]
        return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def load_prepared(root):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    for name, digest in manifest["files"].items():
        if Path(name).name != name or compute_payload_checksum(json.loads((root / name).read_text())) != digest:
            raise ValueError("Prepared enrichment checksum changed")
    return manifest


def prepare(conn, settings, root, count=200):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        manifest = load_prepared(root)
        if manifest["count"] != count:
            raise ValueError("Existing preparation has a different target count")
        return manifest
    enforce_tos_gate(conn, OSM)
    wiki = enforce_tos_gate(conn, WIKI)
    if wiki["license_type"] not in {"CC0", "CC0-1.0"}:
        raise ValueError("Wikidata evidence requires CC0 approval")
    baseline = serving_baseline(conn)
    catalog = get_iceberg_catalog(settings)
    snapshot = catalog.load_table("bronze.raw_poi_events").current_snapshot().snapshot_id
    rows = newest_source_rows(read_table_rows(catalog, "bronze.raw_poi_events", snapshot_id=snapshot))
    selected = select_targets(baseline, rows, count)
    by_identity = {(r["source_name"], r["source_record_id"]): r for r in rows}
    sources = [by_identity[(t["primary_source"], t["primary_source_record_id"])] for t in selected]
    connector = WikidataConnector()
    # Small bounded regional discovery. LIMIT is a sentinel, never a completeness claim.
    west, east = min(t["longitude"] for t in selected) - 0.01, max(t["longitude"] for t in selected) + 0.01
    south, north = min(t["latitude"] for t in selected) - 0.01, max(t["latitude"] for t in selected) + 0.01
    bounds = [round(south, 6), round(west, 6), round(north, 6), round(east, 6)]
    query = """SELECT ?item ?coord WHERE { SERVICE wikibase:box {
        ?item wdt:P625 ?coord . bd:serviceParam wikibase:cornerSouthWest "Point(%s %s)"^^geo:wktLiteral;
        wikibase:cornerNorthEast "Point(%s %s)"^^geo:wktLiteral. } } LIMIT 10001""" % (west, south, east, north)
    with source_lock(conn, wiki["id"]):

        def guard():
            return record_request(
                conn,
                wiki["id"],
                min(wiki["rate_limit_rpm"], 60),
                time.sleep,
                request_job="wikidata_enrichment_evidence",
            )

        discovery_path = root / "discovery-complete.json"
        if discovery_path.exists():
            cached = json.loads(discovery_path.read_text())
            if cached["bounds"] != bounds:
                raise ValueError("Cached discovery belongs to different geographic bounds")
        else:
            with guard(), httpx.Client(timeout=60, headers={"User-Agent": connector.user_agent}) as client:
                response = client.get("https://query.wikidata.org/sparql", params={"query": query, "format": "json"})
                response.raise_for_status()
                cached = {
                    "bounds": bounds,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "response": response.json(),
                }
                discovery_candidates(cached["response"])
                save_json(discovery_path, cached)
        discovered = discovery_candidates(cached["response"])
        qids = set()
        for target, source in zip(selected, sources, strict=True):
            explicit = source_payload(source).get("tags", {}).get("wikidata", "")
            if re.fullmatch(r"Q[1-9]\d*", explicit):
                qids.add(explicit)
            qids.update(
                r["id"]
                for r in discovered
                if haversine_meters(target["latitude"], target["longitude"], r["latitude"], r["longitude"]) <= 500
            )
        if not qids or len(qids) > 1000:
            raise ValueError("Candidate entity batch must contain 1–1000 identities")
        evidence_path = root / "entities.json"
        if evidence_path.exists():
            evidence = json.loads(evidence_path.read_text())
            if evidence["requested_ids"] != sorted(qids):
                raise ValueError("Cached entities belong to different target identities")
        else:
            evidence = {
                "requested_ids": sorted(qids),
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "license": "CC0-1.0",
                "entities": connector.fetch_entities(sorted(qids), min(wiki["rate_limit_rpm"], 60), guard),
            }
            save_json(evidence_path, evidence)
    entities = evidence["entities"]
    records, report = [], []
    for target, source in zip(selected, sources, strict=True):
        comparison = reconcile(target, source, entities)
        record = build_enriched_record(target, source, comparison, entities)
        records.append(record)
        report.append(
            {
                "destination_id": target["id"],
                "name": target["canonical_name"],
                "category": target["category"],
                "source_record_id": source["source_record_id"],
                "baseline_source_checksum": source["payload_checksum"],
                "comparison": comparison,
                "description": record["raw_payload"]["tripmind_enrichment"]["description"],
                "field_evidence": record["raw_payload"]["tripmind_enrichment"]["field_evidence"],
            }
        )
    files = {
        "baseline.json": baseline,
        "targets.json": selected,
        "records.json": records,
        "report.json": report,
        "entities.json": evidence,
        "discovery-complete.json": cached,
    }
    for name, data in files.items():
        save_json(root / name, data)
    manifest = {
        "version": 1,
        "count": count,
        "province_code": "48",
        "prepared_at": datetime.now(timezone.utc).isoformat(),
        "bronze_snapshot_id": snapshot,
        "files": {name: compute_payload_checksum(data) for name, data in files.items()},
        "comparison_counts": {
            status: sum(r["comparison"]["status"] == status for r in report)
            for status in ("MATCHED", "REVIEW_REQUIRED", "NO_MATCH")
        },
    }
    save_json(root / "manifest.json", manifest)
    return manifest
