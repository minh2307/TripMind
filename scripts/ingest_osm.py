"""Run a bounded, registry-approved live OSM batch from the repository root."""

from __future__ import annotations

import argparse
import json

import psycopg

from pipelines.tripmind_de.osm_connector import ingest_osm, validate_bbox
from pipelines.tripmind_de.settings import get_pipeline_settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--province-code", required=True)
    parser.add_argument("--bbox", required=True, help="south,west,north,east; at most one degree per axis")
    parser.add_argument("--replay", action="store_true", help="Ignore watermark; checksum dedup remains enabled")
    args = parser.parse_args()
    try:
        bbox = validate_bbox(args.bbox.split(","))
    except ValueError as exc:
        parser.error(str(exc))
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        result = ingest_osm(conn, settings, bbox, args.province_code, replay=args.replay)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
