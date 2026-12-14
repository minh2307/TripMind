"""Validate an approved administrative asset; optionally publish Bronze then serving."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import psycopg

from pipelines.tripmind_de.admin_units_sync import (
    admin_bronze_rows,
    admin_dataset_checksum,
    load_admin_units_dataset,
    sync_admin_units,
)
from pipelines.tripmind_de.settings import get_pipeline_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    settings = get_pipeline_settings()
    dataset = load_admin_units_dataset(args.dataset, settings)
    rows = admin_bronze_rows(dataset)
    if args.publish:
        with psycopg.connect(settings.database_url) as conn:
            result = sync_admin_units(conn, settings, dataset)
    else:
        result = {
            "version": dataset["version"],
            "checksum": admin_dataset_checksum(dataset),
            "provinces": len(dataset["provinces"]),
            "communes": len(dataset["communes"]),
            "geometry_missing": sum(not r["geometry_geojson"] for r in rows),
        }
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
