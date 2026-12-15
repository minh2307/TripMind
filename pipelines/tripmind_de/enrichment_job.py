"""Frozen evidence collection for the existing-destination enrichment pilot."""

from __future__ import annotations

import json
import os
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
    build_reviewed_records,
    discovery_candidates,
    reconcile,
    select_targets,
    source_payload,
)
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.osm_connector import record_request
from pipelines.tripmind_de.province_crawl import save_json
from pipelines.tripmind_de.silver_transform_dq import _source_time, newest_source_rows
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
        "source-state.json": [
            {
                "source_name": r["source_name"],
                "source_record_id": r["source_record_id"],
                "payload_checksum": r["payload_checksum"],
            }
            for r in rows
        ],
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


def validate_publication_scope(before, after, records):
    previous = {r["id"]: r for r in before}
    observed = {r["id"]: r for r in after}
    if len(previous) != len(before) or len(observed) != len(after) or set(previous) != set(observed):
        raise ValueError("Publication must preserve all existing national IDs")
    descriptions = {
        r["raw_payload"]["tripmind_enrichment"]["destination_id"]: r["raw_payload"]["tripmind_enrichment"][
            "description"
        ]
        for r in records
    }
    for identifier, old in previous.items():
        expected = dict(old)
        if identifier in descriptions:
            expected["description"] = descriptions[identifier]
            expected["data_quality_score"] = min(
                100, old["data_quality_score"] + (5 if not old.get("description") else 0)
            )
        if expected != observed[identifier]:
            raise ValueError(f"Publication changed fields outside the frozen enrichment scope: {identifier}")


def prepare_reviewed(conn, settings, root, previous_root, reviews):
    """Freeze an editorial continuation of an already published enrichment batch."""
    root, previous_root = Path(root), Path(previous_root)
    if root.resolve() == previous_root.resolve():
        raise ValueError("A follow-up must use a fresh root")
    previous = load_prepared(previous_root)
    if (root / "manifest.json").exists():
        manifest = load_prepared(root)
        if manifest.get("reviews_checksum") != compute_payload_checksum(reviews):
            raise ValueError("Existing follow-up belongs to different reviews")
        return manifest
    if not (previous_root / "result.json").exists():
        raise ValueError("The previous enrichment batch must be published first")
    enforce_tos_gate(conn, OSM)
    enforce_tos_gate(conn, WIKI)
    before = serving_baseline(conn)
    ids = {t["id"] for t in json.loads((previous_root / "targets.json").read_text())}
    targets = [t for t in before if t["id"] in ids]
    if len(targets) != previous["count"]:
        raise ValueError("Follow-up must preserve every previous target")
    catalog = get_iceberg_catalog(settings)
    snapshot = catalog.load_table("bronze.raw_poi_events").current_snapshot().snapshot_id
    sources = newest_source_rows(read_table_rows(catalog, "bronze.raw_poi_events", snapshot_id=snapshot))
    current = {(r["source_name"], r["source_record_id"]): r for r in sources}
    old_records = json.loads((previous_root / "records.json").read_text())
    if any(
        (observed := current.get((r["source_name"], r["source_record_id"]))) is None
        or observed["payload_checksum"] != _record_checksum(r)
        or _source_time(observed.get("source_updated_at")) != _source_time(r.get("source_updated_at"))
        for r in old_records
    ):
        raise ValueError("Target source changed since the previous preparation")
    previous_report = json.loads((previous_root / "report.json").read_text())
    records = build_reviewed_records(targets, sources, reviews, previous_report)
    profiles = {r["raw_payload"]["tripmind_enrichment"]["destination_id"]: r["raw_payload"]["tripmind_enrichment"] for r in records}
    report = [{**r, "description": profiles[r["destination_id"]]["description"],
               "field_evidence": profiles[r["destination_id"]]["field_evidence"]} for r in previous_report]
    files = {"baseline.json": before, "targets.json": targets, "records.json": records, "report.json": report,
             "reviews.json": reviews, "source-state.json": [
                 {k: r[k] for k in ("source_name", "source_record_id", "payload_checksum")} for r in sources
             ]}
    root.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        save_json(root / name, data)
    manifest = {"version": 1, "count": len(targets), "province_code": "48",
                "prepared_at": datetime.now(timezone.utc).isoformat(), "bronze_snapshot_id": snapshot,
                "previous_manifest_checksum": compute_payload_checksum(previous),
                "reviews_checksum": compute_payload_checksum(reviews),
                "files": {name: compute_payload_checksum(data) for name, data in files.items()},
                "comparison_counts": previous["comparison_counts"],
                "research_counts": {"reviewed": len(reviews), "descriptions_updated": sum(r.get("description") is not None for r in reviews)}}
    save_json(root / "manifest.json", manifest)
    return manifest


def _record_checksum(record):
    return compute_payload_checksum(
        {
            key: record[key]
            for key in (
                "source_name",
                "source_record_id",
                "province_code",
                "raw_name",
                "latitude",
                "longitude",
                "raw_payload",
            )
        }
    )


def publish(conn, settings, root):
    # Same key as serving sync; keep baseline checks and its transaction serialized.
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(731991)")
    conn.commit()
    try:
        return _publish_locked(conn, settings, root)
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(731991)")
        conn.commit()


def _publish_locked(conn, settings, root):
    from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
    from pipelines.tripmind_de.gold_dbt_runner import run_dbt_gold_marts
    from pipelines.tripmind_de.gold_serving_sync import sync_gold_to_postgis
    from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

    root = Path(root)
    manifest = load_prepared(root)
    before = json.loads((root / "baseline.json").read_text())
    records = json.loads((root / "records.json").read_text())
    if len(records) != manifest["count"] or len({r["source_record_id"] for r in records}) != manifest["count"]:
        raise ValueError("Prepared batch count or identities changed")
    enforce_tos_gate(conn, OSM)
    enforce_tos_gate(conn, WIKI)
    catalog = get_iceberg_catalog(settings)
    frozen = {
        (r["source_name"], r["source_record_id"]): r["payload_checksum"]
        for r in json.loads((root / "source-state.json").read_text())
    }
    current = {
        (r["source_name"], r["source_record_id"]): r["payload_checksum"]
        for r in newest_source_rows(read_table_rows(catalog, "bronze.raw_poi_events"))
    }
    planned = {(r["source_name"], r["source_record_id"]): _record_checksum(r) for r in records}
    if set(frozen) != set(current) or any(
        value not in {frozen[key], planned.get(key)} for key, value in current.items()
    ):
        raise ValueError("Bronze source state changed outside the frozen enrichment batch")
    current_serving = serving_baseline(conn)
    if current_serving != before:
        # A crash after the serving transaction can safely retry its cache/RAG effects.
        if not (root / "release.json").exists():
            raise ValueError("Serving baseline changed since enrichment preparation")
        validate_publication_scope(before, current_serving, records)
    if (root / "result.json").exists():
        validate_publication_scope(before, current_serving, records)
        return json.loads((root / "result.json").read_text())
    if not (root / "bronze.json").exists():
        save_json(root / "bronze.json", ingest_bronze_batch(conn, settings, OSM, records, "48", replay=True))
    if not (root / "silver.json").exists():
        save_json(root / "silver.json", run_silver_transform_and_dq(conn, settings))
    silver = json.loads((root / "silver.json").read_text())
    if silver["quarantined_count"]:
        raise ValueError("Current Silver quarantine is not empty")
    incoming = read_table_rows(
        catalog, "silver.destinations", snapshot_id=silver["silver_snapshots"]["silver.destinations"]
    )
    baseline_by_id = {r["id"]: r for r in before}
    projected = []
    for row in incoming:
        old = baseline_by_id.get(row["destination_id"])
        if old is None:
            raise ValueError("Publication must preserve all existing national IDs")
        projected_row = {
            key: row.get({"id": "destination_id", "administrative_unit_id": "admin_unit_id"}.get(key, key))
            for key in old
        }
        projected_row["opening_hours_json"] = (
            json.loads(row["opening_hours_json"]) if row.get("opening_hours_json") else None
        )
        projected_row["locality"] = old["locality"]
        projected_row["is_stale"] = row["verification_status"] == "STALE"
        projected.append(projected_row)
    validate_publication_scope(before, projected, records)
    if not (root / "release.json").exists():
        release = run_dbt_gold_marts(
            conn,
            settings,
            dbt_bin=os.getenv("TRIPMIND_DBT_EXECUTABLE", str(settings.repo_root / ".venv/bin/dbt")),
            source_snapshots=silver["source_snapshots"],
            silver_snapshots=silver["silver_snapshots"],
            dq_evidence=silver["dq_evidence"],
            schema_evidence=silver["schema_evidence"],
        )
        save_json(root / "release.json", release)
    release = json.loads((root / "release.json").read_text())
    serving = sync_gold_to_postgis(conn, settings, release_id=release["release_id"])
    save_json(root / "serving.json", serving)
    if serving["status"] != "SUCCESS":
        raise ValueError("Serving cache/RAG synchronization requires retry")
    after = serving_baseline(conn)
    validate_publication_scope(before, after, records)
    target_ids = {r["raw_payload"]["tripmind_enrichment"]["destination_id"] for r in records}
    target_rows = [r for r in after if r["id"] in target_ids]
    result = {
        "status": "SUCCESS",
        "release_id": release["release_id"],
        "target_count": len(target_rows),
        "national_destinations": len(after),
        "non_target_business_fields_unchanged": True,
        "with_description": sum(bool(r["description"]) for r in target_rows),
        "with_hours": sum(bool(r["opening_hours_json"]) for r in target_rows),
        "with_ticket_price": sum(r["estimated_ticket_price_vnd"] is not None for r in target_rows),
        "comparison_counts": manifest["comparison_counts"],
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    save_json(root / "result.json", result)
    return result
