"""Processing entrypoint shared by Airflow and focused ingestion tests."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.wikidata_connector import ingest_wikidata

from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.osm_connector import SOURCE_NAME, ingest_osm


@observed_pipeline("run_bronze_job")
def run_bronze_job(db_conn, settings, params):
    mode = params.get("mode", "osm")
    province = params.get("province_code", "ALL")
    replay = bool(params.get("replay", False))
    if mode == "backfill":
        start_raw = params.get("start_date") or params.get("date_from")
        end_raw = params.get("end_date") or params.get("date_to")
        if not start_raw or not end_raw:
            raise ValueError("Historical backfill requires start_date and end_date (exclusive)")
        start = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_raw.replace("Z", "+00:00"))
        start = start.replace(tzinfo=timezone.utc) if start.tzinfo is None else start
        end = end.replace(tzinfo=timezone.utc) if end.tzinfo is None else end
        if start >= end:
            raise ValueError("Backfill date range must be ordered and nonempty")
        source_name = params.get("source_name")
        if not source_name or source_name == "ALL":
            raise ValueError("Historical backfill requires an explicit source_name")
        enforce_tos_gate(db_conn, source_name)
        catalog = get_iceberg_catalog(settings)
        snapshot_id = params.get("source_snapshot_id")
        if snapshot_id is None:
            snapshot = catalog.load_table("bronze.raw_poi_events").current_snapshot()
            if snapshot is None:
                raise ValueError("No retained Bronze snapshot is available for historical backfill")
            snapshot_id = snapshot.snapshot_id
        snapshot_id = int(snapshot_id)
        rows = read_table_rows(catalog, "bronze.raw_poi_events", snapshot_id=snapshot_id)
        selected = []
        for row in rows:
            if row["source_name"] != source_name or (province != "ALL" and row["province_code"] != province):
                continue
            stamp = row.get("source_updated_at")
            if isinstance(stamp, str):
                stamp = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if stamp is None:
                continue
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if start <= stamp < end:
                selected.append({**row, "raw_payload": json.loads(row["raw_payload_json"])})
        result = ingest_bronze_batch(
            db_conn=db_conn,
            settings=settings,
            source_name=source_name,
            records=selected,
            province_code=province,
            replay=True,
        )
        return {
            **result,
            "records_selected": len(selected),
            "source_snapshot_id": snapshot_id,
            "source_snapshots": {"bronze.raw_poi_events": snapshot_id},
            "source_filter": {
                "source_name": source_name,
                "province_code": province,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "source_snapshot_id": snapshot_id,
                "ingestion_ids": sorted(row["ingestion_id"] for row in selected),
            },
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
    if params.get("start_date") or params.get("end_date") or params.get("date_from") or params.get("date_to"):
        raise ValueError("Historical date ranges require mode=backfill; live recrawl cannot supply history")
    if mode == "wikidata":
        return ingest_wikidata(db_conn, settings, params.get("entity_ids") or [], province, replay=replay)
    if mode == "osm":
        if not params.get("bbox"):
            raise ValueError("Live OSM mode requires bbox and a province_code; select seed mode for fixtures")
        return ingest_osm(
            db_conn=db_conn, settings=settings, bbox=params["bbox"], province_code=province, replay=replay
        )
    if mode != "seed":
        raise ValueError("mode must be osm, wikidata, backfill or seed")
    path = settings.repo_root / "pipelines/data/seed_bronze_pois.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    source_name = params.get("source_name", SOURCE_NAME)
    grouped = {}
    for record in records:
        source = record["source_name"]
        if source_name != "ALL" and source != source_name:
            continue
        if province != "ALL" and record.get("province_code") != province:
            continue
        grouped.setdefault(source, []).append(record)
    results = [
        ingest_bronze_batch(
            db_conn=db_conn, settings=settings, source_name=source, records=batch, province_code=province, replay=replay
        )
        for source, batch in grouped.items()
    ]
    return {"batches": results, "records_inserted_iceberg": sum(r["records_inserted_iceberg"] for r in results)}
