"""Prepare a bounded evidence-backed pilot for existing Đà Nẵng destinations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import psycopg

from pipelines.tripmind_de.enrichment_job import prepare, prepare_reviewed, publish
from pipelines.tripmind_de.settings import get_pipeline_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".data/danang-enrichment/pilot"))
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--previous-root", type=Path, default=Path(".data/danang-enrichment/pilot"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--prepare-reviewed", type=Path, help="JSON reviews for every previously pending destination")
    mode.add_argument("--prepare-researched", type=Path, help="Checksummed automatic research directory")
    mode.add_argument("--publish", action="store_true", help="Publish the frozen, reviewed preparation")
    args = parser.parse_args()
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(hashtext('tripmind:province-crawl'))")
            if not cur.fetchone()[0]:
                raise RuntimeError("A province publication is already running")
        conn.commit()
        if args.prepare_researched:
            from pipelines.tripmind_de.destination_research import load_research
            from pipelines.tripmind_de.enrichment_job import load_prepared

            load_research(args.prepare_researched, load_prepared(args.previous_root))
            result = prepare_reviewed(conn, settings, args.root, args.previous_root,
                                      json.loads((args.prepare_researched / "reviews.json").read_text()))
        elif args.prepare_reviewed:
            result = prepare_reviewed(conn, settings, args.root, args.previous_root,
                                      json.loads(args.prepare_reviewed.read_text()))
        else:
            result = prepare(conn, settings, args.root, args.count) if args.prepare_only else publish(conn, settings, args.root)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
