"""Query historical Iceberg contents or restore an approved release through the serving gate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from pipelines.tripmind_de import gold_serving_sync  # noqa: E402
from pipelines.tripmind_de.gold_release import load_release, query_snapshot, read_release_table  # noqa: E402
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog  # noqa: E402
from pipelines.tripmind_de.settings import get_pipeline_settings  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog-uri', help='Optional local SQL catalog URI for disposable/offline verification')
    parser.add_argument('--warehouse', help='Local SQL catalog warehouse URI')
    sub = parser.add_subparsers(dest='command', required=True)
    query = sub.add_parser('query')
    query.add_argument('--table', required=True)
    selector = query.add_mutually_exclusive_group(required=True)
    selector.add_argument('--snapshot-id', type=int)
    selector.add_argument('--timestamp')
    selector.add_argument('--release-id')
    restore = sub.add_parser('restore')
    restore.add_argument('--release-id', required=True)
    sub.add_parser('freshness')
    sub.add_parser('retry-cache')
    args = parser.parse_args(argv)
    settings = get_pipeline_settings()
    if args.catalog_uri:
        from pyiceberg.catalog.sql import SqlCatalog
        catalog = SqlCatalog('release', uri=args.catalog_uri, warehouse=args.warehouse)
    else:
        catalog = get_iceberg_catalog(settings)
    if args.command == 'query':
        rows = (read_release_table(catalog, load_release(catalog,args.release_id),args.table) if args.release_id else
                query_snapshot(catalog,args.table,snapshot_id=args.snapshot_id,timestamp=args.timestamp))
        result = {'table':args.table, 'rows':rows}
    else:
        with psycopg.connect(settings.database_url) as conn:
            if args.command == 'restore':
                result = gold_serving_sync.restore_release(conn,settings,args.release_id,catalog=catalog)
            elif args.command == 'freshness':
                result = gold_serving_sync.refresh_destination_freshness(conn,settings)
            else:
                result = gold_serving_sync.retry_cache_invalidations(conn,settings)
    print(json.dumps(result,default=str,ensure_ascii=False))
    return result


if __name__ == '__main__':
    main()
