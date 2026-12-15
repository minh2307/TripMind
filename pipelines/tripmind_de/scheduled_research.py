"""Agent-independent, resumable source research and guarded conditional publication."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx

from pipelines.tripmind_de.destination_research import Collector, collect_research, load_research
from pipelines.tripmind_de.direct_source_discovery import DirectCollector
from pipelines.tripmind_de.enrichment_job import load_prepared, prepare_reviewed, publish
from pipelines.tripmind_de.province_crawl import save_json
from pipelines.tripmind_de.text_utils import compute_payload_checksum


def _read(path):
    value = json.loads(Path(path).read_text())
    if compute_payload_checksum(value['value']) != value['checksum']:
        raise ValueError('Scheduled research state checksum changed')
    return value['value']


def _save(path, value):
    save_json(path, {'value': value, 'checksum': compute_payload_checksum(value)})


def _scope(root):
    load_prepared(root)
    targets = json.loads((Path(root) / 'targets.json').read_text())
    keys = ('id', 'canonical_name', 'category', 'latitude', 'longitude', 'primary_source', 'primary_source_record_id')
    return [{k: t[k] for k in keys} for t in sorted(targets, key=lambda t: t['id'])]


def run_research_job(conn, settings, root, run_id, api_key=None, *, bootstrap_root=None,
                     ledger_path=None, hold_path=None, client=None, provider='direct', catalog_path=None):
    """Hold the existing province lock across collection, publication and state advancement."""
    if provider not in {'direct', 'brave'}:
        raise ValueError('Unknown research provider')
    if provider == 'brave' and (not isinstance(api_key, str) or not api_key.strip()):
        raise ValueError('Search API key is required; configure tripmind_brave_search or BRAVE_SEARCH_API_KEY')
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 500:
        raise ValueError('A bounded stable run ID is required')
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(hashtext('tripmind:province-crawl'))")
        acquired = cur.fetchone()[0]
    conn.commit()
    if not acquired:
        raise RuntimeError('Another province publication or research run is active')
    try:
        return _run_locked(conn, settings, Path(root), run_id, api_key,
                           bootstrap_root=bootstrap_root, ledger_path=ledger_path, hold_path=hold_path, client=client,
                           provider=provider, catalog_path=catalog_path)
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(hashtext('tripmind:province-crawl'))")
        conn.commit()


def _run_locked(conn, settings, root, run_id, api_key, *, bootstrap_root, ledger_path, hold_path, client, provider, catalog_path):
    repo = settings.repo_root
    bootstrap = Path(bootstrap_root or repo / '.data/danang-enrichment/reviewed').resolve()
    ledger_path = Path(ledger_path or repo / '.specify/specs/danang-enrichment-200/research-183.json')
    hold_path = Path(hold_path or repo / '.specify/specs/danang-enrichment-200/automation-decisions.json')
    seed = load_prepared(bootstrap)
    if not (bootstrap / 'result.json').exists():
        raise ValueError('Bootstrap batch must already be published')
    ledger = json.loads(ledger_path.read_text())
    catalog_file = Path(catalog_path or repo / '.specify/specs/danang-enrichment-200/automation-discovery.json')
    catalog = json.loads(catalog_file.read_text()) if provider == 'direct' and catalog_file.exists() else None
    catalog_checksum = compute_payload_checksum(catalog) if provider == 'direct' else None
    frozen_scope = _scope(bootstrap)
    config = {'seed_manifest': compute_payload_checksum(seed), 'scope': compute_payload_checksum(frozen_scope),
              'ledger': compute_payload_checksum(ledger)}
    state_path = root / 'state.json'
    if not state_path.exists():
        decisions = json.loads(hold_path.read_text())
        names = {t['id']: t['canonical_name'] for t in frozen_scope}
        if len({r['destination_id'] for r in decisions}) != len(decisions) or any(names.get(r['destination_id']) != r['name'] for r in decisions):
            raise ValueError('Bootstrap review queue differs from frozen identities')
        state = {'version': 1, 'config': config, 'publication_root': str(bootstrap),
                 'holds': [r for r in decisions if r['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'],
                 'latest_research_root': None, 'last_run': None}
        _save(state_path, state)
    state = _read(state_path)
    if state.get('version') != 1 or state['config'] != config or _scope(state['publication_root']) != frozen_scope:
        raise ValueError('Scheduled research configuration or frozen identity scope changed')
    active_path = root / 'active-publication.json'
    active = _read(active_path) if active_path.exists() else None
    if active and active['status'] == 'PENDING' and (active['run_id'] != run_id or active.get('provider', 'brave') != provider):
        # A previous serving/cache failure owns partially applied data; finish it first.
        return _run_locked(conn, settings, root, active['run_id'], api_key,
                           bootstrap_root=bootstrap_root, ledger_path=ledger_path, hold_path=hold_path, client=client,
                           provider=active.get('provider', 'brave'), catalog_path=catalog_path)
    label = ('direct:' if provider == 'direct' else '') + run_id
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, 'tripmind:destination-research:' + label))
    run = root / 'runs' / identity
    request_path, result_path = run / 'request.json', run / 'job-result.json'
    if result_path.exists():
        completed = _read(result_path)
        request = _read(request_path)
        load_research(run / 'research', load_prepared(request['state']['publication_root']))
        # Reconcile a crash between recording success and advancing the durable pointer.
        if compute_payload_checksum(state) == request['state_checksum']:
            _save(state_path, completed['next_state'])
        if active and active['run_id'] == run_id and active['status'] == 'PENDING':
            _save(active_path, {**active, 'status': 'COMPLETE'})
        return completed['output']
    if request_path.exists():
        request = _read(request_path)
        if request['run_id'] != run_id or request['state_checksum'] != compute_payload_checksum(state):
            raise ValueError('Stale unfinished run cannot replace newer research state')
        if request.get('provider', 'brave') != provider or request.get('catalog_checksum') != catalog_checksum:
            raise ValueError('Research provider or source catalog changed during retry')
    else:
        observed_path = root / 'observed-holds.json'
        observed = _read(observed_path) if observed_path.exists() else []
        names = {t['id']: t['canonical_name'] for t in frozen_scope}
        if len({r['destination_id'] for r in observed}) != len(observed) or any(names.get(r['destination_id']) != r['name'] for r in observed):
            raise ValueError('Observed holds differ from frozen identities')
        holds = {r['destination_id']: r for r in state['holds'] + observed}
        request = {'run_id': run_id, 'state_checksum': compute_payload_checksum(state), 'state': state,
                   'hold_seed': list(holds.values()), 'provider': provider, 'catalog_checksum': catalog_checksum}
        _save(request_path, request)
    previous_root = Path(state['publication_root'])
    research_root = run / 'research'

    def persist_conflict(decision):
        if decision['decision'] != 'IDENTITY_OR_OPERATION_REVIEW':
            return
        path = root / 'observed-holds.json'
        observed = {r['destination_id']: r for r in _read(path)} if path.exists() else {}
        observed[decision['destination_id']] = {k: decision[k] for k in ('destination_id', 'name', 'decision', 'identity_basis')}
        _save(path, list(observed.values()))

    def collect(http_client):
        collector = DirectCollector(research_root, http_client) if provider == 'direct' else Collector(
            research_root, http_client, search_api_key=api_key, retry_failed_searches=True)
        return collect_research(previous_root, ledger, research_root,
            collector, previous_decisions=request['hold_seed'], require_search_success=provider == 'brave',
            on_decision=persist_conflict, provider=provider, source_catalog=catalog)
    if (research_root / 'manifest.json').exists():
        manifest = load_research(research_root, load_prepared(previous_root))
    elif provider == 'brave' and not api_key:
        raise ValueError('Unfinished API research needs its key; sealed publication recovery does not')
    elif client is None:
        with httpx.Client() as http_client:
            manifest = collect(http_client)
    else:
        manifest = collect(client)
    load_research(research_root, load_prepared(previous_root))
    decisions = json.loads((research_root / 'decisions.json').read_text())
    holds = [{k: r[k] for k in ('destination_id', 'name', 'decision', 'identity_basis')}
             for r in decisions if r['decision'] == 'IDENTITY_OR_OPERATION_REVIEW']
    eligible = manifest['descriptions_updated']
    next_publication = previous_root
    publication = None
    if eligible:
        prepared = run / 'publication'
        reviews = json.loads((research_root / 'reviews.json').read_text())
        journal = root / 'observed-holds.json'
        held_ids = {r['destination_id'] for r in _read(journal)} if journal.exists() else set()
        if any(r['destination_id'] in held_ids and r.get('description') is not None for r in reviews):
            raise ValueError('A newly observed review hold blocks this frozen publication')
        frozen = prepare_reviewed(conn, settings, prepared, previous_root, reviews)
        if frozen['research_counts']['descriptions_updated'] != eligible:
            raise ValueError('Prepared changes differ from grounded research')
        _save(active_path, {'status': 'PENDING', 'run_id': run_id, 'provider': provider})
        publication = publish(conn, settings, prepared)
        if publication.get('status') != 'SUCCESS':
            raise RuntimeError('Publication/cache/RAG gates require retry')
        next_publication = prepared.resolve()
    output = {'status': 'PUBLISHED' if eligible else 'NO_ELIGIBLE_CHANGES', 'job_id': identity,
              'provider': provider,
              'research_count': manifest['research_count'], 'descriptions_updated': eligible,
              'primary_reason_counts': manifest.get('primary_reason_counts', {}),
              'held_for_review': len(holds), 'candidate_only': manifest['decision_counts'].get('CANDIDATE_ONLY', 0),
              'research_root': str(research_root), 'release_id': publication.get('release_id') if publication else None}
    next_state = {**state, 'publication_root': str(next_publication), 'holds': holds,
                  'latest_research_root': str(research_root), 'last_run': identity}
    _save(result_path, {'output': output, 'next_state': next_state})
    _save(state_path, next_state)
    if eligible:
        _save(active_path, {'status': 'COMPLETE', 'run_id': run_id, 'provider': provider})
    return output
