"""Run the same daily research job as Airflow, with no agent or LLM dependency."""
from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pipelines.tripmind_de.enrichment_job import load_prepared
from pipelines.tripmind_de.destination_research import export_reason_report
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt
from pipelines.tripmind_de.scheduled_research import run_research_job
from pipelines.tripmind_de.settings import get_pipeline_settings


def main():
    settings = get_pipeline_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=settings.repo_root / '.data/destination-research')
    parser.add_argument('--bootstrap-root', type=Path, default=settings.repo_root / '.data/danang-enrichment/reviewed')
    parser.add_argument('--ledger', type=Path, default=settings.repo_root / '.specify/specs/danang-enrichment-200/research-183.json')
    parser.add_argument('--hold-ledger', type=Path, default=settings.repo_root / '.specify/specs/danang-enrichment-200/automation-decisions.json')
    parser.add_argument('--provider', choices=['direct', 'brave'], default='direct', help='Free direct sources by default; Brave is explicit opt-in')
    parser.add_argument('--source-catalog', type=Path, help='Optional frozen URL catalog for direct mode')
    parser.add_argument('--run-id', default=str(uuid.uuid4()), help='Reuse exactly this ID to retry a failed run')
    parser.add_argument('--check-config', action='store_true', help='Offline configuration check; makes no API/DB requests')
    parser.add_argument('--export-report', type=Path, metavar='RESEARCH_ROOT', help='Export the frozen per-destination reason report; no network/DB')
    parser.add_argument('--output', type=Path, help='CSV review export path; defaults to RESEARCH_ROOT/reasons.csv')
    args = parser.parse_args()
    if args.export_report:
        try:
            output = args.output or args.export_report / 'reasons.csv'
            count = export_reason_report(args.export_report, output)
            print(json.dumps({'status': 'EXPORTED', 'count': count, 'output': str(output)}, ensure_ascii=False))
            return 0
        except (OSError, ValueError, KeyError) as error:
            print(json.dumps({'status': 'FAILED', 'error_type': type(error).__name__}))
            return 1
    key = os.getenv('BRAVE_SEARCH_API_KEY', '').strip() if args.provider == 'brave' else None
    if args.provider == 'brave' and not key:
        print(json.dumps({'status': 'CONFIGURATION_REQUIRED', 'missing': ['BRAVE_SEARCH_API_KEY']}))
        return 2
    try:
        load_prepared(args.bootstrap_root)
        for path in (args.ledger, args.hold_ledger):
            json.loads(path.read_text())
        if args.check_config:
            print(json.dumps({'status': 'READY', 'provider': args.provider, 'credential_required': args.provider == 'brave', 'live_sources_checked': False}))
            return 0
        context = {'run_id': args.run_id, 'logical_date': datetime.now(timezone.utc)}
        result = execute_pipeline_attempt(context, 'dag_destination_research', settings,
            lambda conn, meta: run_research_job(conn, settings, args.root, meta['run_id'], key,
                bootstrap_root=args.bootstrap_root, ledger_path=args.ledger, hold_path=args.hold_ledger,
                provider=args.provider, catalog_path=args.source_catalog))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps({'status': 'FAILED', 'error_type': type(error).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
