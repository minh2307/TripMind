"""Processing entrypoint shared by Airflow and focused ingestion tests."""

from __future__ import annotations

import json

from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.osm_connector import SOURCE_NAME, ingest_osm


@observed_pipeline("run_bronze_job")
def run_bronze_job(db_conn, settings, params):
    mode = params.get("mode", "osm")
    province = params.get("province_code", "ALL")
    replay = bool(params.get("replay", False))
    if mode == "osm":
        if not params.get("bbox"):
            raise ValueError("Live OSM mode requires bbox and a province_code; select seed mode for fixtures")
        return ingest_osm(
            db_conn=db_conn, settings=settings, bbox=params["bbox"], province_code=province, replay=replay
        )
    if mode != "seed":
        raise ValueError("mode must be osm or seed")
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
