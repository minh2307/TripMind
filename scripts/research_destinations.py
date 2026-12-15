"""Research the unresolved destinations in a published enrichment batch; never publish here."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import httpx

from pipelines.tripmind_de.destination_research import Collector, collect_research


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous-root', type=Path, default=Path('.data/danang-enrichment/reviewed'))
    parser.add_argument('--ledger', type=Path, default=Path('.specify/specs/danang-enrichment-200/research-183.json'))
    parser.add_argument('--root', type=Path, default=Path('.data/danang-enrichment/automated-research'))
    parser.add_argument('--discovery-results', type=Path, help='Connected-search candidate JSON for the exact unresolved scope')
    args = parser.parse_args()
    with httpx.Client() as client:
        manifest = collect_research(args.previous_root, json.loads(args.ledger.read_text()), args.root,
            Collector(args.root, client, search_api_key=os.getenv('BRAVE_SEARCH_API_KEY')),
            discovery=json.loads(args.discovery_results.read_text()) if args.discovery_results else None)
    print(json.dumps({k: v for k, v in manifest.items() if k != 'files'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
