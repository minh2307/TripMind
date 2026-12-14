"""Prepare a bounded evidence-backed pilot for existing Đà Nẵng destinations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import psycopg

from pipelines.tripmind_de.enrichment_job import prepare
from pipelines.tripmind_de.settings import get_pipeline_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".data/danang-enrichment/pilot"))
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--prepare-only", action="store_true", required=True)
    args = parser.parse_args()
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(hashtext('tripmind:province-crawl'))")
            if not cur.fetchone()[0]:
                raise RuntimeError("A province publication is already running")
        conn.commit()
        result = prepare(conn, settings, args.root, args.count)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
