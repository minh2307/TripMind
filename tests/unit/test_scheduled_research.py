"""Scheduled research must survive restarts/retries without weakening publication gates."""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from pipelines.tripmind_de import scheduled_research as job
from pipelines.tripmind_de import destination_research as research
from pipelines.tripmind_de.destination_enrichment import OSM, build_enriched_record
from pipelines.tripmind_de.province_crawl import save_json
from pipelines.tripmind_de.text_utils import compute_payload_checksum


@pytest.fixture
def setup(tmp_path, monkeypatch):
    seed = tmp_path / 'seed'
    target = {'id': 'one', 'canonical_name': 'Bãi biển Mỹ Khê', 'category': 'BEACH', 'locality': 'Phường An Hải',
              'latitude': 16.0592, 'longitude': 108.2468, 'province_code': '48', 'primary_source': OSM,
              'primary_source_record_id': 'node/1', 'description': 'Bãi biển Mỹ Khê tại Phường An Hải, Đà Nẵng.'}
    source = {'source_name': OSM, 'source_record_id': 'node/1', 'raw_name': target['canonical_name'], 'province_code': '48',
              'latitude': target['latitude'], 'longitude': target['longitude'], 'source_updated_at': '2026-12-15T00:00:00Z',
              'raw_payload': {'tags': {'natural': 'beach'}}}
    record = build_enriched_record(target, source, {'status': 'NO_MATCH', 'entity_id': None, 'review': []}, [])
    files = {'targets.json': [target], 'records.json': [record], 'reviews.json': [{'destination_id': 'one', 'name': target['canonical_name'], 'description': None, 'decision': 'CANDIDATE_ONLY'}]}
    for name, value in files.items():
        save_json(seed / name, value)
    save_json(seed / 'manifest.json', {'count': 1, 'files': {k: compute_payload_checksum(v) for k, v in files.items()}})
    save_json(seed / 'result.json', {'status': 'SUCCESS', 'release_id': 'old-release'})
    ledger, holds = tmp_path / 'ledger.json', tmp_path / 'holds.json'
    save_json(ledger, [{'destination_id': 'one', 'name': target['canonical_name'], 'description': None, 'candidates': []}])
    save_json(holds, [{'destination_id': 'one', 'name': target['canonical_name'], 'decision': 'IDENTITY_OR_OPERATION_REVIEW', 'identity_basis': 'Branch conflict remains unresolved', 'description': None}])
    real_collector = research.Collector
    monkeypatch.setattr(job, 'Collector', lambda root, client, **kw: real_collector(root, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None, **kw))
    class Connection:
        def cursor(self):
            return self
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def execute(self, *args):
            pass
        def fetchone(self):
            return (True,)
        def commit(self):
            pass
        def rollback(self):
            pass
    return {'conn': Connection(), 'settings': SimpleNamespace(repo_root=tmp_path), 'root': tmp_path / 'runtime',
            'bootstrap_root': seed, 'ledger_path': ledger, 'hold_path': holds, 'api_key': 'test-secret-never-persist', 'provider': 'brave'}


def test_missing_key_stops_before_network_or_destination_writes(setup):
    with pytest.raises(ValueError, match='API key'):
        job.run_research_job(**{**setup, 'api_key': ''}, run_id='day-1')
    assert not setup['root'].exists()


def test_noop_runs_keep_conflict_queue_across_restart_and_completed_replay_is_offline(setup, monkeypatch):
    monkeypatch.setattr(job, 'prepare_reviewed', lambda *a, **kw: pytest.fail('No-op prepared a publication'))
    monkeypatch.setattr(job, 'publish', lambda *a, **kw: pytest.fail('No-op published destination data'))
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'web': {'results': []}}))) as client:
        first = job.run_research_job(**setup, run_id='day-1', client=client)
        save_json(setup['hold_path'], [])
        second = job.run_research_job(**setup, run_id='day-2', client=client)
    assert first['status'] == second['status'] == 'NO_ELIGIBLE_CHANGES'
    assert first['held_for_review'] == second['held_for_review'] == 1
    assert first['primary_reason_counts'] == {'PREVIOUS_CONFLICT_HOLD': 1}
    state_before = (setup['root'] / 'state.json').read_bytes()
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Completed replay attempted network'))) as client:
        assert job.run_research_job(**setup, run_id='day-1', client=client) == first
    assert (setup['root'] / 'state.json').read_bytes() == state_before
    assert 'test-secret-never-persist' not in ''.join(p.read_text() for p in setup['root'].rglob('*.json'))


def test_on_site_search_snippets_cannot_supply_facts_when_articles_are_unreadable(setup, monkeypatch):
    from pipelines.tripmind_de.direct_source_discovery import DirectCollector
    save_json(setup['hold_path'], [])
    monkeypatch.setattr(job, 'DirectCollector', lambda root, client: DirectCollector(root, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None))
    monkeypatch.setattr(job, 'publish', lambda *a, **kw: pytest.fail('Search snippets caused publication'))
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.path == '/':
            action = {'@type': 'SearchAction', 'target': f'https://{request.url.host}/search?q={{search_term_string}}'}
            return httpx.Response(200, text='<script type="application/ld+json">' + json.dumps(action) + '</script>', headers={'content-type': 'text/html'})
        if request.url.path == '/sitemap.xml':
            return httpx.Response(200, text='<urlset/>')
        if request.url.path == '/search':
            return httpx.Response(200, text='<article><a href="/beach">Bãi biển Mỹ Khê</a><p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p></article>', headers={'content-type': 'text/html'})
        return httpx.Response(404)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = job.run_research_job(**{**setup, 'provider': 'direct', 'api_key': None}, run_id='site-search', client=client)
    assert result['descriptions_updated'] == 0
    assert result['primary_reason_counts'] == {'NO_READABLE_APPROVED_SOURCE': 1}
    manifest = json.loads((Path(result['research_root']) / 'manifest.json').read_text())
    assert manifest['site_query_records'] == 2
    assert manifest['new_search_candidates'] == 0


def test_known_pdf_is_read_even_when_new_search_fills_the_article_budget(setup, monkeypatch):
    import io
    from pypdf import PdfWriter
    from pipelines.tripmind_de.direct_source_discovery import DirectCollector
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    raw = io.BytesIO()
    writer.write(raw)
    ledger = json.loads(setup['ledger_path'].read_text())
    ledger[0]['candidates'] = [{'url': 'https://dsvh.gov.vn/place.pdf'}]
    save_json(setup['ledger_path'], ledger)
    class WithResults(DirectCollector):
        def direct_candidates(self, *args):
            return {'status': 'DIRECT_SOURCES', 'candidates': [{'url': f'https://baodanang.vn/article{i}'} for i in range(6)]}
    monkeypatch.setattr(job, 'DirectCollector', lambda root, client: WithResults(root, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None))
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.path.endswith('.pdf'):
            return httpx.Response(200, content=raw.getvalue(), headers={'content-type': 'application/pdf'})
        return httpx.Response(200, text='<title>Bãi biển Mỹ Khê</title><p>Phường An Hải.</p>', headers={'content-type': 'text/html'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = job.run_research_job(**{**setup, 'provider': 'direct', 'api_key': None}, run_id='pdf-budget', client=client)
    manifest = json.loads((Path(result['research_root']) / 'manifest.json').read_text())
    assert len(manifest['binary_files']) == 1
    assert result['held_for_review'] == 1 and result['descriptions_updated'] == 0


def test_failed_search_has_no_complete_manifest_and_successful_retry_recovers(setup, monkeypatch):
    monkeypatch.setattr(job, 'publish', lambda *a, **kw: pytest.fail('API failure published destination data'))
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(401, text='invalid credential')) ) as client:
        with pytest.raises(RuntimeError, match='Search API'):
            job.run_research_job(**setup, run_id='retry-day', client=client)
    assert not list((setup['root'] / 'runs').glob('*/research/manifest.json'))
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'web': {'results': []}}))) as client:
        result = job.run_research_job(**setup, run_id='retry-day', client=client)
    assert result['status'] == 'NO_ELIGIBLE_CHANGES'


def test_unfinished_stale_run_cannot_rewind_newer_state(setup):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(429))) as client:
        with pytest.raises(RuntimeError):
            job.run_research_job(**setup, run_id='old-day', client=client)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'web': {'results': []}}))) as client:
        job.run_research_job(**setup, run_id='new-day', client=client)
        before = (setup['root'] / 'state.json').read_bytes()
        with pytest.raises(ValueError, match='Stale'):
            job.run_research_job(**setup, run_id='old-day', client=client)
    assert (setup['root'] / 'state.json').read_bytes() == before


def _positive_transport(request):
    if request.url.host == 'api.search.brave.com':
        return httpx.Response(200, json={'web': {'results': [
            {'title': 'Mỹ Khê', 'url': 'https://danangfantasticity.com/beach'},
            {'title': 'Mỹ Khê', 'url': 'https://baodanang.vn/beach'}]}})
    if request.url.path == '/robots.txt':
        return httpx.Response(404)
    text = ('Bãi biển Mỹ Khê thuộc phường An Hải, Đà Nẵng, có bờ cát trắng.' if request.url.host == 'danangfantasticity.com'
            else 'Bãi biển Mỹ Khê sở hữu dải cát trắng mịn, tại phường An Hải.')
    return httpx.Response(200, text=f'<title>Bãi biển Mỹ Khê</title><article><p>{text}</p></article>', headers={'content-type': 'text/html'})


def _publication_backend(setup, monkeypatch, fail_first=False):
    calls = []
    save_json(setup['hold_path'], [])
    def prepare(conn, settings, prepared, previous, reviews):
        records = json.loads((previous / 'records.json').read_text())
        assert reviews[0]['description'].endswith('Bãi biển có bờ cát trắng.')
        records[0]['raw_payload']['tripmind_enrichment']['description'] = reviews[0]['description']
        files = {'targets.json': json.loads((previous / 'targets.json').read_text()), 'reviews.json': reviews, 'records.json': records}
        for name, value in files.items():
            save_json(prepared / name, value)
        manifest = {'count': 1, 'files': {k: compute_payload_checksum(v) for k, v in files.items()}, 'research_counts': {'descriptions_updated': 1}}
        save_json(prepared / 'manifest.json', manifest)
        return manifest
    def publish(conn, settings, prepared):
        calls.append(prepared)
        if fail_first and len(calls) == 1:
            return {'status': 'CACHE_RETRY_REQUIRED'}
        result = {'status': 'SUCCESS', 'release_id': 'verified-release'}
        save_json(prepared / 'result.json', result)
        return result
    monkeypatch.setattr(job, 'prepare_reviewed', prepare)
    monkeypatch.setattr(job, 'publish', publish)
    return calls


def test_grounded_success_advances_publication_once_and_excludes_accepted_record_next_day(setup, monkeypatch):
    _publication_backend(setup, monkeypatch)
    with httpx.Client(transport=httpx.MockTransport(_positive_transport)) as client:
        first = job.run_research_job(**setup, run_id='publish-day', client=client)
        state = json.loads((setup['root'] / 'state.json').read_text())['value']
        published = Path(state['publication_root'])
        assert first['status'] == 'PUBLISHED' and first['descriptions_updated'] == 1
        assert published != setup['bootstrap_root'] and (published / 'result.json').exists()
        assert job.run_research_job(**setup, run_id='publish-day', client=client) == first
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Accepted record searched again'))) as client:
        second = job.run_research_job(**setup, run_id='after-publication', client=client)
    assert second['research_count'] == 0 and second['status'] == 'NO_ELIGIBLE_CHANGES'


def test_serving_gate_failure_never_advances_pointer_and_retry_resumes(setup, monkeypatch):
    _publication_backend(setup, monkeypatch, fail_first=True)
    with httpx.Client(transport=httpx.MockTransport(_positive_transport)) as client:
        with pytest.raises(RuntimeError, match='gates'):
            job.run_research_job(**setup, run_id='publication-retry', client=client)
        state = json.loads((setup['root'] / 'state.json').read_text())['value']
        assert Path(state['publication_root']) == setup['bootstrap_root']
        result = job.run_research_job(**setup, run_id='publication-retry', client=client)
    assert result['status'] == 'PUBLISHED' and result['release_id'] == 'verified-release'


def test_corrupted_state_stops_without_network(setup):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'web': {'results': []}}))) as client:
        job.run_research_job(**setup, run_id='first', client=client)
    p = setup['root'] / 'state.json'
    p.write_text(p.read_text().replace('Branch conflict remains unresolved', 'silently altered'))
    with pytest.raises(ValueError, match='checksum'):
        job.run_research_job(**setup, run_id='next')


def test_next_day_recovers_pending_publication_before_any_fresh_research(setup, monkeypatch):
    _publication_backend(setup, monkeypatch, fail_first=True)
    with httpx.Client(transport=httpx.MockTransport(_positive_transport)) as client:
        with pytest.raises(RuntimeError, match='gates'):
            job.run_research_job(**setup, run_id='pending-day', client=client)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Fresh search ran before publication recovery'))) as client:
        recovered = job.run_research_job(**setup, run_id='next-day', client=client)
    assert recovered['status'] == 'PUBLISHED'
    state = json.loads((setup['root'] / 'state.json').read_text())['value']
    assert Path(state['publication_root']).joinpath('result.json').exists()
    assert json.loads((setup['root'] / 'active-publication.json').read_text())['value']['status'] == 'COMPLETE'


def test_conflict_found_before_later_api_failure_survives_a_new_day(setup, monkeypatch):
    seed = setup['bootstrap_root']
    targets = json.loads((seed / 'targets.json').read_text())
    records = json.loads((seed / 'records.json').read_text())
    reviews = json.loads((seed / 'reviews.json').read_text())
    second = {**targets[0], 'id': 'two', 'canonical_name': 'Bãi biển Non Nước', 'primary_source_record_id': 'node/2'}
    source = {k: records[0][k] for k in ('source_name', 'source_record_id', 'province_code', 'raw_name', 'latitude', 'longitude', 'source_updated_at')}
    source.update(source_record_id='node/2', raw_name=second['canonical_name'], raw_payload={'tags': {'natural': 'beach'}})
    records.append(build_enriched_record(second, source, {'status': 'NO_MATCH', 'entity_id': None, 'review': []}, []))
    targets.append(second)
    reviews.append({'destination_id': 'two', 'name': second['canonical_name'], 'description': None, 'decision': 'CANDIDATE_ONLY'})
    files = {'targets.json': targets, 'records.json': records, 'reviews.json': reviews}
    for name, value in files.items():
        save_json(seed / name, value)
    save_json(seed / 'manifest.json', {'count': 2, 'files': {k: compute_payload_checksum(v) for k, v in files.items()}})
    ledger = json.loads(setup['ledger_path'].read_text()) + [{'destination_id': 'two', 'name': second['canonical_name'], 'description': None, 'candidates': []}]
    save_json(setup['ledger_path'], ledger)
    save_json(setup['hold_path'], [])
    monkeypatch.setattr(job, 'prepare_reviewed', lambda *a, **kw: pytest.fail('Previously observed conflict was submitted for publication'))
    def failing_day(request):
        if request.url.host == 'api.search.brave.com' and 'Non Nước' in request.url.params['q']:
            return httpx.Response(429)
        response = _positive_transport(request)
        if request.url.host == 'danangfantasticity.com' and request.url.path != '/robots.txt':
            response = httpx.Response(200, text=response.text + '<script type="application/ld+json">{"@type":"Beach","name":"Bãi biển Mỹ Khê","geo":{"latitude":14.0,"longitude":108.0}}</script>', headers={'content-type': 'text/html'})
        return response
    with httpx.Client(transport=httpx.MockTransport(failing_day)) as client:
        with pytest.raises(RuntimeError, match='Search API'):
            job.run_research_job(**setup, run_id='interrupted', client=client)
    def next_day(request):
        if request.url.host == 'api.search.brave.com' and 'Non Nước' in request.url.params['q']:
            return httpx.Response(200, json={'web': {'results': []}})
        return _positive_transport(request)
    with httpx.Client(transport=httpx.MockTransport(next_day)) as client:
        result = job.run_research_job(**setup, run_id='next-fresh-day', client=client)
    assert result['held_for_review'] == 1 and result['status'] == 'NO_ELIGIBLE_CHANGES'


def test_new_journal_hold_blocks_replay_of_older_frozen_positive_evidence(setup, monkeypatch):
    _publication_backend(setup, monkeypatch)
    original_prepare = job.prepare_reviewed
    def fail_preparation(*args, **kwargs):
        raise RuntimeError('Temporary preparation outage')
    monkeypatch.setattr(job, 'prepare_reviewed', fail_preparation)
    with httpx.Client(transport=httpx.MockTransport(_positive_transport)) as client:
        with pytest.raises(RuntimeError, match='preparation outage'):
            job.run_research_job(**setup, run_id='older-positive', client=client)
    # This is the durable effect of another interrupted run detecting a new conflict.
    job._save(setup['root'] / 'observed-holds.json', [{'destination_id': 'one', 'name': 'Bãi biển Mỹ Khê',
              'decision': 'IDENTITY_OR_OPERATION_REVIEW', 'identity_basis': 'New coordinate conflict'}])
    monkeypatch.setattr(job, 'prepare_reviewed', original_prepare)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Frozen retry made a network request'))) as client:
        with pytest.raises(ValueError, match='hold'):
            job.run_research_job(**setup, run_id='older-positive', client=client)
    assert Path(json.loads((setup['root'] / 'state.json').read_text())['value']['publication_root']) == setup['bootstrap_root']


def test_direct_mode_needs_no_key_or_search_api_and_preserves_replay(setup, monkeypatch):
    from pipelines.tripmind_de.direct_source_discovery import DirectCollector
    monkeypatch.setattr(job, 'DirectCollector', lambda root, client: DirectCollector(root, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None), raising=False)
    options = {**setup, 'api_key': None, 'provider': 'direct'}
    _publication_backend(setup, monkeypatch)
    ledger = json.loads(setup['ledger_path'].read_text())
    ledger[0]['candidates'] = [{'url': 'https://danangfantasticity.com/beach'}, {'url': 'https://baodanang.vn/beach'}]
    save_json(setup['ledger_path'], ledger)
    def direct_source(request):
        assert request.url.host in {'baodanang.vn', 'danangfantasticity.com', 'thanhnien.vn'}, 'Free mode called a paid/search-engine service'
        return _positive_transport(request)
    with httpx.Client(transport=httpx.MockTransport(direct_source)) as client:
        result = job.run_research_job(**options, run_id='free-day', client=client)
    assert result['status'] == 'PUBLISHED' and result['provider'] == 'direct'
    manifest = json.loads((Path(result['research_root']) / 'manifest.json').read_text())
    assert manifest['provider'] == 'direct' and manifest['new_search_candidates'] == 0
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Completed direct replay attempted network'))) as client:
        assert job.run_research_job(**options, run_id='free-day', client=client) == result


def test_same_label_in_direct_mode_cannot_reuse_brave_search_artifacts(setup, monkeypatch):
    from pipelines.tripmind_de.direct_source_discovery import DirectCollector
    monkeypatch.setattr(job, 'DirectCollector', lambda root, client: DirectCollector(root, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None), raising=False)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'web': {'results': []}}))) as client:
        paid = job.run_research_job(**setup, run_id='same-label', client=client)
    def direct_only(request):
        assert request.url.host in {'baodanang.vn', 'thanhnien.vn'}, 'Direct mode used paid/search-engine discovery'
        return httpx.Response(404)
    with httpx.Client(transport=httpx.MockTransport(direct_only)) as client:
        free = job.run_research_job(**{**setup, 'api_key': None, 'provider': 'direct'}, run_id='same-label', client=client)
    assert free['job_id'] != paid['job_id'] and free['provider'] == 'direct'
    assert free['held_for_review'] == 1


def test_free_mode_can_finish_a_sealed_legacy_publication_without_api_calls(setup, monkeypatch):
    _publication_backend(setup, monkeypatch, fail_first=True)
    with httpx.Client(transport=httpx.MockTransport(_positive_transport)) as client:
        with pytest.raises(RuntimeError, match='gates'):
            job.run_research_job(**setup, run_id='legacy-pending', client=client)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Legacy publication recovery issued a paid request'))) as client:
        result = job.run_research_job(**{**setup, 'api_key': None, 'provider': 'direct'}, run_id='free-recovery', client=client)
    assert result['status'] == 'PUBLISHED'
