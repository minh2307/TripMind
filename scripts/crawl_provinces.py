"""Continue one province at a time through ingestion, quality gates and publication."""
from __future__ import annotations

import argparse
from pathlib import Path
import psycopg

from pipelines.tripmind_de.province_crawl import prepare_extract, run_queue
from pipelines.tripmind_de.settings import get_pipeline_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('.data/province-crawl'))
    parser.add_argument('--queue',type=Path,default=Path('.specify/specs/province-crawl-schedule/queue.json'))
    parser.add_argument('--prepare-only',action='store_true')
    parser.add_argument('--limit',type=int,help='Pilot run limit; omit to continue until the queue completes')
    args = parser.parse_args()
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(hashtext('tripmind:province-crawl'))")
            if not cur.fetchone()[0]:
                raise RuntimeError('Another province crawl is already running')
        conn.commit()
        prepare_extract(conn,settings,args.root)
        if not args.prepare_only:
            run_queue(conn,settings,args.queue,args.root,args.limit)


if __name__ == '__main__':
    main()
