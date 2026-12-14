"""Run approved bounded OSM/Wikidata ingest or historical Bronze backfill."""

from __future__ import annotations
import argparse
import json
import psycopg
from pipelines.tripmind_de.ingestion_job import run_bronze_job
from pipelines.tripmind_de.settings import get_pipeline_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["osm", "wikidata", "backfill"], required=True)
    parser.add_argument("--source-name", default="OSM_OVERPASS_GEOFABRIK")
    parser.add_argument("--province-code", required=True)
    parser.add_argument("--bbox", help="south,west,north,east")
    parser.add_argument("--entity-ids", help="Comma-separated Q IDs, at most 1000")
    parser.add_argument("--start-date")
    parser.add_argument("--end-date", help="Exclusive UTC date or timestamp")
    parser.add_argument("--source-snapshot-id", type=int)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    params = vars(args)
    if args.bbox:
        params["bbox"] = args.bbox.split(",")
    if args.entity_ids:
        params["entity_ids"] = args.entity_ids.split(",")
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        result = run_bronze_job(conn, settings, params)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
