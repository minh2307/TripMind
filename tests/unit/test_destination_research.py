"""Regression proofs for autonomous publication boundaries, using real HTML parsing."""
from copy import deepcopy
from pathlib import Path

import httpx
import pytest

from pipelines.tripmind_de import destination_research as research


def destination(category='BEACH', name='Bãi biển Mỹ Khê', locality='Phường An Hải'):
    return {'id': 'one', 'canonical_name': name, 'category': category, 'locality': locality,
            'latitude': 16.0592, 'longitude': 108.2468, 'description': f'{name} tại {locality}, Đà Nẵng.'}


def record(**tags):
    return {'raw_payload': {'tags': tags}}


def page(url, body, title='Bãi biển Mỹ Khê', **extra):
    document = research.parse_document(f'<html><head><title>{title}</title></head><body><article>{body}</article></body></html>')
    return {'url': url, 'status': 'OK', 'retrieved_at': '2026-12-15T00:00:00Z', **document, **extra}


def test_only_two_independent_subject_grounded_sources_publish_original_fact():
    pages = [page('https://danangfantasticity.com/my-khe', '<p>Bãi biển Mỹ Khê thuộc phường An Hải, Đà Nẵng, có bờ cát trắng.</p>'),
             page('https://baodanang.vn/my-khe', '<p>Bãi biển Mỹ Khê sở hữu dải cát trắng mịn, tại phường An Hải.</p>')]
    decision = research.evaluate(destination(), record(natural='beach'), {'decision': 'CANDIDATE_ONLY'}, pages)
    assert decision['decision'] == 'PLACE_CORROBORATED'
    assert decision['description'] == 'Bãi biển Mỹ Khê tại Phường An Hải, Đà Nẵng. Bãi biển có bờ cát trắng.'
    assert len(decision['sources']) == 2
    assert decision['wikidata_match_accepted'] is False
    assert research.evaluate(destination(), record(natural='beach'), {}, pages[:1])['description'] is None


@pytest.mark.parametrize('second_url', ['https://www.danangfantasticity.com/other', 'https://danang.gov.vn/other', 'https://mapcarta.com/other'])
def test_same_publisher_or_osm_mirror_is_not_an_independent_vote(second_url):
    a = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>')
    b = page(second_url, '<p>Phường An Hải có bãi biển Mỹ Khê với bờ cát trắng.</p>')
    assert research.evaluate(destination(), record(natural='beach'), {}, [a, b])['description'] is None


def test_identical_syndicated_text_does_not_count_twice():
    a = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê thuộc phường An Hải và có bờ cát trắng.</p>')
    b = {**a, 'url': 'https://baodanang.vn/copy'}
    assert research.evaluate(destination(), record(natural='beach'), {}, [a, b])['description'] is None


def test_a_mapped_operator_still_requires_exact_branch_address():
    target = destination('FOOD', 'Hoa Hiên', 'Phường Hội An Đông')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải', 'addr:city': 'Hội An'})
    valid = page('https://hoahienrestaurant.com/about', '<p>Hoa Hiên, 35 Trần Quang Khải, Hội An, là nhà hàng phục vụ món Việt Nam.</p>', 'Hoa Hiên')
    result = research.evaluate(target, source, {}, [valid])
    assert result['description'].endswith('Thực đơn có các món Việt Nam.')
    assert len(result['sources']) == 1
    wrong = page(valid['url'], '<p>Hoa Hiên, 99 Trần Quang Khải, Hội An. Nhà hàng phục vụ món Việt Nam.</p>', 'Hoa Hiên')
    result = research.evaluate(target, source, {}, [wrong])
    assert result['description'] is None
    assert result['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'


def test_prior_conflict_is_never_auto_overridden():
    target = destination('FOOD', 'Hoa Hiên')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải', 'addr:city': 'Hội An'})
    good = page('https://hoahienrestaurant.com/', '<p>Hoa Hiên, 35 Trần Quang Khải. Nhà hàng phục vụ món Việt Nam.</p>', 'Hoa Hiên')
    result = research.evaluate(target, source, {'decision': 'IDENTITY_OR_OPERATION_REVIEW', 'identity_basis': 'Relocation unresolved'}, [good])
    assert result['description'] is None
    assert result['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'
    assert 'Relocation unresolved' in result['identity_basis']


@pytest.mark.parametrize('body', [
    '<p>Bãi biển Mỹ Khê ở Quảng Ngãi, có bờ cát trắng.</p>',
    '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><aside>Bãi biển khác có cát trắng.</aside>',
    '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><div class="related-posts"><p>Bãi biển khác có cát trắng.</p></div>',
    '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><p>Bãi biển An Bàng có cát trắng.</p>',
    '<p>Bãi biển Mỹ Khê thuộc phường An Hải nhưng không có cát trắng.</p>',
])
def test_unrelated_footer_negated_or_wrong_locality_facts_are_not_published(body):
    pages = [page('https://danangfantasticity.com/beach', body), page('https://baodanang.vn/beach', body.replace('thuộc', 'nằm ở'))]
    assert research.evaluate(destination(), record(natural='beach'), {}, pages)['description'] is None


def test_structured_coordinate_conflict_overrules_textual_evidence():
    document = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>')
    document['entities'] = [{'@type': 'Beach', 'name': 'Bãi biển Mỹ Khê', 'geo': {'latitude': 15.0, 'longitude': 108.0}}]
    result = research.evaluate(destination(), record(natural='beach'), {}, [document])
    assert result['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'
    assert result['description'] is None


def test_failed_or_demo_pages_never_supply_evidence():
    a = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>')
    for b in [{**a, 'status': 'ROBOTS_DENIED', 'url': 'https://baodanang.vn/beach'},
              {**a, 'url': 'https://dt.gov.vn/data/beach'},
              {**a, 'url': 'https://baodanang.vn/beach', 'blocks': a['blocks'] + ['Số liệu minh họa.']}]:
        assert research.evaluate(destination(), record(natural='beach'), {}, [a, b])['description'] is None


def test_manifest_scope_keeps_accepted_descriptions_and_catches_duplicate_ids():
    previous = [{'destination_id': 'one', 'name': 'Bãi biển Mỹ Khê', 'description': None},
                {'destination_id': 'done', 'name': 'Already reviewed', 'description': 'Existing accepted description'}]
    ledger = [{'destination_id': 'one', 'name': 'Bãi biển Mỹ Khê', 'description': None, 'candidates': []}]
    targets = [destination(), {**destination(), 'id': 'done', 'canonical_name': 'Already reviewed'}]
    scope = research.pending_scope(targets, previous, ledger)
    assert [x['destination_id'] for x in scope] == ['one']
    for bad in [ledger + deepcopy(ledger), [{**ledger[0], 'name': 'Wrong place'}], [{**ledger[0], 'destination_id': 'outside'}]]:
        with pytest.raises(ValueError):
            research.pending_scope(targets, previous, bad)


@pytest.mark.parametrize('url', ['http://baodanang.vn/x', 'https://localhost/x', 'https://127.0.0.1/x',
                                  'https://[::1]/x', 'https://169.254.169.254/x', 'https://user:pass@baodanang.vn/x',
                                  'https://baodanang.vn:8000/x'])
def test_unsafe_urls_are_rejected_before_any_request(url):
    with pytest.raises(ValueError):
        research.public_url(url)


def test_collector_obeys_robots_and_reuses_cache_without_network(tmp_path):
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nDisallow: /private\n')
        return httpx.Response(200, text='<html><title>Test</title><article><p>Test content.</p></article></html>', headers={'content-type': 'text/html'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        assert collector.fetch('https://baodanang.vn/private')['status'] == 'ROBOTS_DENIED'
        result = collector.fetch('https://baodanang.vn/public')
        assert result['status'] == 'OK'
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('cache replay attempted network'))) as client:
        collector = research.Collector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        assert collector.fetch('https://baodanang.vn/public') == result
    cached = next(p for p in Path(tmp_path).glob('pages/*.json') if 'Test content' in p.read_text())
    cached.write_text(cached.read_text().replace('Test content', 'Tampered text'))
    with pytest.raises(ValueError, match='checksum'):
        collector.fetch('https://baodanang.vn/public')


def test_search_uses_rss_links_as_candidates_only_and_records_failure(tmp_path):
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(200, text='<rss><channel><item><title>Beach</title><link>https://baodanang.vn/beach</link><description>cát trắng</description></item></channel></rss>')
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        result = collector.search('Bãi biển Mỹ Khê')
    assert result['status'] == 'OK'
    assert result['candidates'] == [{'title': 'Beach', 'url': 'https://baodanang.vn/beach'}]
    assert 'description' not in result


def test_redirect_to_private_network_is_rejected(tmp_path):
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(302, headers={'location': 'https://127.0.0.1/secret'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        assert collector.fetch('https://baodanang.vn/redirect')['status'] == 'FETCH_FAILED'


def test_frozen_research_handoff_rejects_changed_evidence_or_previous_manifest(tmp_path):
    previous = {'version': 1, 'count': 2}
    root = tmp_path / 'research'
    root.mkdir()
    from pipelines.tripmind_de.province_crawl import save_json
    from pipelines.tripmind_de.text_utils import compute_payload_checksum
    decision = {'destination_id': 'one', 'description': None}
    save_json(root / 'decisions.json', [decision])
    manifest = {'policy_version': research.POLICY_VERSION, 'previous_manifest_checksum': compute_payload_checksum(previous),
                'files': {'decisions.json': compute_payload_checksum([decision])}}
    save_json(root / 'manifest.json', manifest)
    assert research.load_research(root, previous) == manifest
    with pytest.raises(ValueError, match='previous'):
        research.load_research(root, {**previous, 'count': 3})
    save_json(root / 'decisions.json', [{**decision, 'description': 'Unverified text'}])
    with pytest.raises(ValueError, match='checksum'):
        research.load_research(root, previous)


def test_real_collection_freezes_exact_scope_and_preserves_previous_reviews(tmp_path):
    from pipelines.tripmind_de.destination_enrichment import OSM, build_enriched_record
    from pipelines.tripmind_de.province_crawl import save_json
    from pipelines.tripmind_de.text_utils import compute_payload_checksum

    old, root = tmp_path / 'previous', tmp_path / 'research'
    old.mkdir()
    targets = [destination() | {'primary_source': OSM, 'primary_source_record_id': 'node/1'},
               destination(name='Already reviewed') | {'id': 'done', 'primary_source': OSM, 'primary_source_record_id': 'node/2'}]
    sources = [{'source_name': OSM, 'source_record_id': f'node/{i+1}', 'province_code': '48', 'raw_name': t['canonical_name'],
                'latitude': t['latitude'], 'longitude': t['longitude'], 'source_updated_at': '2026-12-15T00:00:00Z',
                'raw_payload': {'tags': {'natural': 'beach'}}} for i, t in enumerate(targets)]
    records = [build_enriched_record(t, s, {'status': 'NO_MATCH', 'entity_id': None, 'review': []}, []) for t, s in zip(targets, sources, strict=True)]
    previous_reviews = [{'destination_id': t['id'], 'name': t['canonical_name'], 'description': None if t['id'] == 'one' else 'Existing accepted description'} for t in targets]
    files = {'targets.json': targets, 'records.json': records, 'reviews.json': previous_reviews}
    for name, value in files.items():
        save_json(old / name, value)
    save_json(old / 'manifest.json', {'count': 2, 'files': {k: compute_payload_checksum(v) for k, v in files.items()}})
    save_json(old / 'result.json', {'status': 'SUCCESS'})
    ledger = [{'destination_id': 'one', 'name': 'Bãi biển Mỹ Khê', 'description': None, 'candidates': []}]

    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.host == 'www.bing.com':
            return httpx.Response(200, text='<rss><channel><item><link>https://danangfantasticity.com/beach</link></item><item><link>https://baodanang.vn/beach</link></item></channel></rss>')
        text = ('Bãi biển Mỹ Khê, phường An Hải, có bờ cát trắng.' if request.url.host == 'baodanang.vn'
                else 'Bãi biển Mỹ Khê sở hữu dải cát trắng mịn, tại phường An Hải.')
        return httpx.Response(200, text=f'<html><title>Bãi biển Mỹ Khê</title><article><p>{text}</p></article></html>', headers={'content-type': 'text/html'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(root, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        manifest = research.collect_research(old, ledger, root, collector, progress=lambda *a, **kw: None)
        assert manifest['research_count'] == manifest['descriptions_updated'] == 1
        assert manifest['primary_reason_counts'] == {'EVIDENCE_ACCEPTED': 1}
        reasons = __import__('json').loads((root / 'reasons.json').read_text())
        assert len(reasons) == 1 and reasons[0]['destination_id'] == 'one'
        assert reasons[0]['reason_label'] == research.REASON_LABELS['EVIDENCE_ACCEPTED']
        assert len(reasons[0]['diagnostics']) == 2
        reviews = __import__('json').loads((root / 'reviews.json').read_text())
        assert {r['destination_id']: r['description'] is None for r in reviews} == {'one': False, 'done': True}
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Frozen replay attempted network'))) as client:
        collector = research.Collector(root, client)
        assert research.collect_research(old, ledger, root, collector) == manifest
        with pytest.raises(ValueError, match='different frozen inputs'):
            research.collect_research(old, [{**ledger[0], 'candidates': [{'url': 'https://baodanang.vn/changed'}]}], root, collector)


def test_operator_facts_from_a_different_street_branch_are_held():
    target = destination('FOOD', 'Hoa Hiên', 'Phường Hội An Đông')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải', 'addr:city': 'Hội An'})
    document = page('https://hoahienrestaurant.com/locations', '<p>Hoa Hiên: 35 Trần Quang Khải, Hội An.</p><p>Hoa Hiên tại 10 Nguyễn Thái Học phục vụ món Nhật Bản.</p>', 'Hoa Hiên Restaurant')
    decision = research.evaluate(target, source, {}, [document])
    assert decision['description'] is None
    assert decision['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'


@pytest.mark.parametrize('text', [
    'Bãi biển Mỹ Khê thuộc phường An Hải. Du khách từ Mỹ Khê có thể ghé Cù Lao Chàm để xem rạn san hô.',
    'Bãi biển Mỹ Khê ở phường An Hải là nơi bắt đầu chuyến đi Cù Lao Chàm để ngắm rạn san hô.',
    'Bãi biển Mỹ Khê ở phường An Hải có khách tham quan Cù Lao Chàm và rạn san hô.',
    'Bãi biển Mỹ Khê ở phường An Hải. Bãi biển An Bàng có cát trắng.',
    'Bãi biển Mỹ Khê ở phường An Hải không có cát trắng. Bãi biển An Bàng có cát trắng.',
])
def test_cooccurring_other_attraction_fact_is_not_a_subject_predicate(text):
    pages = [page('https://danangfantasticity.com/beach', '<p>' + text + '</p>'),
             page('https://baodanang.vn/beach', '<p>' + text.replace('thuộc', 'nằm trong') + '</p>')]
    assert research.evaluate(destination(), record(natural='beach'), {}, pages)['description'] is None


def test_vietnamese_closure_notice_overrules_good_operator_evidence():
    target = destination('FOOD', 'Hoa Hiên')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải', 'addr:city': 'Hội An'})
    document = page('https://hoahienrestaurant.com/', '<p>Hoa Hiên hiện đóng cửa vĩnh viễn.</p><p>Hoa Hiên tại 35 Trần Quang Khải phục vụ món Việt Nam.</p>', 'Hoa Hiên Restaurant')
    decision = research.evaluate(target, source, {}, [document])
    assert decision['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'
    assert decision['description'] is None


def test_attributed_source_is_not_independent_even_with_a_long_unique_wrapper():
    sentence = 'Bãi biển Mỹ Khê thuộc phường An Hải và có bờ cát trắng.'
    first = page('https://danangfantasticity.com/beach', '<p>' + sentence + '</p>')
    second = page('https://baodanang.vn/beach', '<p>Theo Cổng thông tin du lịch Đà Nẵng (danangfantasticity.com), ' + sentence + ' Bài viết sử dụng toàn bộ thông tin từ nguồn này, giới thiệu điểm đến cho mùa du lịch sắp tới.</p>')
    assert research.evaluate(destination(), record(natural='beach'), {}, [first, second])['description'] is None


def test_cache_envelopes_are_bound_to_requested_url(tmp_path):
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(200, text='<html><title>Other</title></html>', headers={'content-type': 'text/html'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        collector.fetch('https://baodanang.vn/other')
        path = next((tmp_path / 'pages').glob('*.json'))
        import hashlib
        swapped = tmp_path / 'pages' / (hashlib.sha256('https://baodanang.vn/target'.encode()).hexdigest() + '.json')
        swapped.write_bytes(path.read_bytes())
        with pytest.raises(ValueError, match='identity'):
            collector.fetch('https://baodanang.vn/target')


def test_api_search_accepts_only_candidate_urls_and_never_leaks_credentials(tmp_path):
    def respond(request):
        assert request.url.host == 'api.search.brave.com'
        return httpx.Response(200, json={'web': {'results': [{'title': 'Beach', 'url': 'https://baodanang.vn/beach', 'description': 'unsupported snippet'}]}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, search_api_key='test-only-placeholder', sleep=lambda _: None)
        result = collector.search('Mỹ Khê')
    assert result['status'] == 'OK'
    assert result['candidates'] == [{'title': 'Beach', 'url': 'https://baodanang.vn/beach'}]
    assert 'test-only-placeholder' not in str(result)
    assert 'unsupported snippet' not in str(result)


@pytest.mark.parametrize('extra', [
    'Chi nhánh Hoa Hiên tại 10 nguyễn thái học có món Nhật Bản.',
    'Hoa Hiên ngừng phục vụ món Nhật Bản từ năm 2025.',
    'Hoa Hiên từng phục vụ món Nhật Bản trước đây.',
])
def test_lowercase_branch_and_discontinued_menu_facts_cannot_publish(extra):
    target = destination('FOOD', 'Hoa Hiên')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải', 'addr:city': 'Hội An'})
    doc = page('https://hoahienrestaurant.com/', '<p>Hoa Hiên: 35 Trần Quang Khải.</p><p>' + extra + '</p>', 'Hoa Hiên Restaurant')
    assert research.evaluate(target, source, {}, [doc])['description'] is None


def test_subject_in_comparison_or_itinerary_preamble_is_not_the_fact_owner():
    pages = [page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><p>So sánh với Bãi biển Mỹ Khê, An Bàng sở hữu bờ cát trắng mịn và không gian thanh bình.</p>'),
             page('https://baodanang.vn/beach', '<p>Bãi biển Mỹ Khê nằm ở phường An Hải.</p><p>Từ Bãi biển Mỹ Khê, bãi biển An Bàng có cát trắng trải dài bên bờ.</p>')]
    assert research.evaluate(destination(), record(natural='beach'), {}, pages)['description'] is None


def test_a_hotels_private_beach_is_not_the_named_public_beach():
    pages = [page('https://danangfantasticity.com/beach', '<p>Mỹ Khê Hotel thuộc phường An Hải. Mỹ Khê Hotel có bãi biển cát trắng riêng cho khách lưu trú.</p>', 'Mỹ Khê Hotel'),
             page('https://baodanang.vn/beach', '<p>Mỹ Khê Hotel ở phường An Hải. Mỹ Khê Hotel sở hữu bờ cát trắng và khu nghỉ dưỡng đẹp.</p>', 'Mỹ Khê Hotel')]
    assert research.evaluate(destination(), record(natural='beach'), {}, pages)['description'] is None


@pytest.mark.parametrize('body', [
    '<p>Thông báo: Nhà hàng đã đóng cửa vĩnh viễn.</p><p>Hoa Hiên: 35 Trần Quang Khải. Hoa Hiên phục vụ món Việt Nam.</p>',
    '<p>Hoa Hiên: 35 Trần Quang Khải. Hoa Hiên có đối tác phục vụ món Nhật Bản.</p>',
])
def test_page_notice_and_indirect_predicates_never_publish(body):
    target = destination('FOOD', 'Hoa Hiên')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải', 'addr:city': 'Hội An'})
    assert research.evaluate(target, source, {}, [page('https://hoahienrestaurant.com/', body, 'Hoa Hiên Restaurant')])['description'] is None


def test_separate_source_attribution_paragraph_is_not_an_independent_vote():
    first = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê thuộc phường An Hải, Đà Nẵng, có bờ cát trắng.</p>')
    second = page('https://baodanang.vn/beach', '<p>Bãi biển Mỹ Khê sở hữu dải cát trắng mịn, tại phường An Hải.</p><p>Nguồn: Cổng thông tin du lịch Đà Nẵng (danangfantasticity.com).</p>')
    assert research.evaluate(destination(), record(natural='beach'), {}, [first, second])['description'] is None


def test_attributed_negative_evidence_still_overrides_positive_operator_evidence():
    target = destination('FOOD', 'Hoa Hiên')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải'})
    good = page('https://hoahienrestaurant.com/', '<p>Hoa Hiên: 35 Trần Quang Khải. Hoa Hiên phục vụ món Việt Nam.</p>', 'Hoa Hiên Restaurant')
    warning = page('https://baodanang.vn/news', '<p>Hoa Hiên đã đóng cửa vĩnh viễn.</p><p>Nguồn: Thông báo của nhà hàng.</p>', 'Hoa Hiên Restaurant')
    result = research.evaluate(target, source, {}, [good, warning])
    assert result['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'
    assert result['description'] is None


def test_electric_oven_replacing_wood_fired_oven_is_not_wood_fired_pizza():
    target = destination('FOOD', 'Hoa Hiên')
    source = record(amenity='restaurant', website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải'})
    document = page('https://hoahienrestaurant.com/', '<p>Hoa Hiên: 35 Trần Quang Khải. Hoa Hiên phục vụ pizza lò điện thay lò củi.</p>', 'Hoa Hiên Restaurant')
    assert research.evaluate(target, source, {}, [document])['description'] is None


@pytest.mark.parametrize('text', [
    'Biển Mỹ Khê thuộc phường An Hải, du khách dễ dàng di chuyển đến các điểm tham quan.',
    'Bãi biển Mỹ Khê thuộc phường An Hải. Phía Đông của bãi biển là biển khơi.',
])
def test_directions_and_dong_cua_homophone_are_not_closure_notices(text):
    document = page('https://danangfantasticity.com/beach', '<p>' + text + '</p>')
    result = research.evaluate(destination(), record(natural='beach'), {}, [document])
    assert result['decision'] == 'CANDIDATE_ONLY'
    assert 'conflicts' not in result


def test_preserved_previously_accepted_reviews_never_reenter_pending_scope():
    targets = [destination(), {**destination(), 'id': 'done', 'canonical_name': 'Already reviewed'}]
    prior = [{'destination_id': 'one', 'name': 'Bãi biển Mỹ Khê', 'description': None},
             {'destination_id': 'done', 'name': 'Already reviewed', 'description': None, 'decision': 'PRESERVE_PREVIOUS_REVIEW'}]
    ledger = [{'destination_id': 'one', 'name': 'Bãi biển Mỹ Khê', 'description': None}]
    assert [r['destination_id'] for r in research.pending_scope(targets, prior, ledger)] == ['one']


def test_scheduled_search_retries_failed_cache_and_records_safe_http_status(tmp_path):
    attempts = 0
    def respond(request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, text='quota exhausted')
        return httpx.Response(200, json={'web': {'results': []}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, search_api_key='test-placeholder', retry_failed_searches=True, sleep=lambda _: None)
        failed = collector.search('Beach')
        assert failed['status'] == 'SEARCH_FAILED' and failed['http_status'] == 429
        assert collector.search('Beach')['status'] == 'OK'


def test_real_article_heading_resolves_a_generic_portal_title_without_related_content():
    doc = research.parse_document('''<title>Đô thị cổ Hội An</title><main>
      <nav>OpenStreetMap</nav><article><header><h1>Tháp Khương Mỹ</h1></header>
      <div class="entry-content"><p>Tháp Khương Mỹ thuộc xã Tam Xuân.</p>
      <p>Tháp Khương Mỹ có kiến trúc Chăm.</p></div>
      <div class="related-posts"><article><h2>Khách sạn khác</h2><p>Nguồn: nơi khác.</p></article></div>
      </article></main>''')
    assert 'Tháp Khương Mỹ' in doc['headings']
    assert not any('Nguồn:' in b or 'OpenStreetMap' in b for b in doc['blocks'])
    target = destination('CULTURE', 'Tháp Khương Mỹ', 'Xã Tam Xuân')
    assert research._page_identity(target, record(historic='ruins'), doc, 'OFFICIAL_HERITAGE')[0]


def test_single_structured_article_body_is_a_reader_fallback_not_an_arbitrary_entity_description():
    import json
    article = {'@type': 'NewsArticle', 'headline': 'Bãi biển Mỹ Khê',
               'articleBody': 'Bãi biển Mỹ Khê thuộc phường An Hải. Bãi biển Mỹ Khê có cát trắng.'}
    doc = research.parse_document('<title>Cổng thông tin</title><script type="application/ld+json">' + json.dumps(article) + '</script>')
    assert article['articleBody'] in doc['blocks']
    assert 'Bãi biển Mỹ Khê' in doc['headings']
    assert research._page_identity(destination(), record(), doc, 'NEWS')[0]
    unsafe = {'@type': 'Hotel', 'name': 'Bãi biển Mỹ Khê', 'description': article['articleBody']}
    assert not research.parse_document('<script type="application/ld+json">' + json.dumps(unsafe) + '</script>')['blocks']
    ambiguous = [article, {**article, 'headline': 'Bãi biển khác'}]
    assert not research.parse_document('<script type="application/ld+json">' + json.dumps(ambiguous) + '</script>')['blocks']


def test_natural_explicit_subject_clause_supplies_only_its_fact_without_promotional_prose():
    a = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><p>Được biết đến với cảnh quan ven biển, Bãi biển Mỹ Khê sở hữu bờ cát trắng mịn trải dài, làn nước trong xanh và không gian rộng mở.</p>')
    b = page('https://baodanang.vn/beach', '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>')
    result = research.evaluate(destination(), record(natural='beach'), {}, [a, b])
    assert result['description'] == destination()['description'] + ' Bãi biển có bờ cát trắng.'
    assert result['primary_reason'] == 'EVIDENCE_ACCEPTED'
    assert len(result['sources']) == 2


@pytest.mark.parametrize('sentence', [
    'Được biết đến với cảnh quan ven biển, Bãi biển Mỹ Khê không còn sở hữu bờ cát trắng mịn trải dài.',
    'Được biết đến với cảnh quan ven biển, Bãi biển Mỹ Khê có cát trắng theo tin đồn chưa được xác minh.',
    'Bãi biển Mỹ Khê sở hữu bờ cát trắng, nhưng thông tin này đã bị bác bỏ.',
    'Bãi biển Mỹ Khê có cát trắng của bãi biển An Bàng.',
    'So sánh với Bãi biển Mỹ Khê, bãi biển An Bàng sở hữu cát trắng.',
    'Bãi biển Mỹ Khê từng có cát trắng, hiện nay đã bị xói lở.',
])
def test_reader_extensions_keep_negative_uncertain_and_other_subject_claims_blocked(sentence):
    documents = [page(url, '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><p>' + sentence + '</p>')
                 for url in ['https://danangfantasticity.com/beach', 'https://baodanang.vn/beach']]
    assert research.evaluate(destination(), record(), {}, documents)['description'] is None


def test_reasons_distinguish_one_publisher_unreadable_sources_identity_and_sentence_failures():
    one = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>')
    result = research.evaluate(destination(), record(), {}, [one])
    assert result['primary_reason'] == 'INSUFFICIENT_INDEPENDENT_SOURCES'
    assert result['diagnostics'][0]['identity_confirmed'] is True
    assert result['diagnostics'][0]['supported_facts'] == ['WHITE_SAND']
    pdf = {**one, 'status': 'UNSUPPORTED_CONTENT', 'content_type': 'application/pdf'}
    result = research.evaluate(destination(), record(), {}, [pdf])
    assert result['primary_reason'] == 'NO_READABLE_APPROVED_SOURCE'
    assert 'PDF_UNSUPPORTED' in result['reason_codes']
    wrong = page(one['url'], '<p>Khách sạn thuộc phường An Hải.</p>', 'Khách sạn')
    assert 'NAME_NOT_CONFIRMED' in research.evaluate(destination(), record(), {}, [wrong])['reason_codes']
    indirect = page(one['url'], '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><p>Từ Bãi biển Mỹ Khê có thể đến An Bàng xem cát trắng.</p>')
    assert 'FACT_SENTENCE_NOT_GROUNDED' in research.evaluate(destination(), record(), {}, [indirect])['reason_codes']


def test_preserved_conflict_explains_hold_instead_of_relabelling_it_missing_evidence():
    doc = page('https://baodanang.vn/beach', '<p>Bãi biển Mỹ Khê có cát trắng.</p>')
    result = research.evaluate(destination(), record(), {'decision': 'IDENTITY_OR_OPERATION_REVIEW', 'identity_basis': 'Address differs'}, [doc])
    assert result['primary_reason'] == 'PREVIOUS_CONFLICT_HOLD'
    assert result['identity_basis'] == 'Address differs'
    assert result['description'] is None
    assert result['diagnostics'][0]['reason_codes'] == ['PREVIOUS_CONFLICT_HOLD']


def test_narrow_article_body_does_not_hide_outer_closure_or_source_attribution():
    target = destination('FOOD', 'Hoa Hiên')
    source = record(website='https://hoahienrestaurant.com', **{'addr:housenumber': '35', 'addr:street': 'Trần Quang Khải'})
    doc = page('https://hoahienrestaurant.com/', '<p>Thông báo: Nhà hàng đã đóng cửa.</p><div class="entry-content"><p>Hoa Hiên tại 35 Trần Quang Khải phục vụ món Việt Nam.</p></div>', 'Hoa Hiên Restaurant')
    assert research.evaluate(target, source, {}, [doc])['decision'] == 'IDENTITY_OR_OPERATION_REVIEW'
    a = page('https://danangfantasticity.com/beach', '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>')
    b = page('https://baodanang.vn/beach', '<p>Nguồn: Cổng du lịch.</p><div class="entry-content"><p>Bãi biển Mỹ Khê sở hữu dải cát trắng mịn, tại phường An Hải.</p></div>')
    assert research.evaluate(destination(), record(), {}, [a, b])['description'] is None


def test_sealed_policy_three_evidence_remains_readable_after_reader_upgrade(tmp_path):
    from pipelines.tripmind_de.province_crawl import save_json
    from pipelines.tripmind_de.text_utils import compute_payload_checksum
    previous = {'version': 1}
    value = {'policy_version': 3, 'previous_manifest_checksum': compute_payload_checksum(previous), 'files': {}}
    save_json(tmp_path / 'manifest.json', value)
    assert research.load_research(tmp_path, previous) == value


def test_reason_csv_export_checks_frozen_coverage_and_escapes_spreadsheet_formulas(tmp_path):
    import csv
    from pipelines.tripmind_de.province_crawl import save_json
    from pipelines.tripmind_de.text_utils import compute_payload_checksum
    rows = [{'destination_id': 'one', 'name': '=untrusted()', 'decision': 'CANDIDATE_ONLY',
             'primary_reason': 'NO_APPROVED_SOURCE', 'reason_label': research.REASON_LABELS['NO_APPROVED_SOURCE'],
             'reason_codes': ['NO_APPROVED_SOURCE'], 'identity_basis': 'No page', 'description': None,
             'source_urls': [], 'page_status_counts': {}, 'skipped_candidate_counts': {}, 'diagnostics': []}]
    manifest = {'policy_version': research.POLICY_VERSION, 'research_count': 1, 'target_ids': ['one'],
                'files': {'reasons.json': compute_payload_checksum(rows)}}
    save_json(tmp_path / 'reasons.json', rows)
    save_json(tmp_path / 'manifest.json', manifest)
    output = tmp_path / 'review.csv'
    assert research.export_reason_report(tmp_path, output) == 1
    exported = list(csv.DictReader(output.open(encoding='utf-8-sig')))
    assert exported[0]['name'] == "'=untrusted()"
    assert exported[0]['reason_label'] == rows[0]['reason_label']
    save_json(tmp_path / 'reasons.json', [{**rows[0], 'primary_reason': 'EVIDENCE_ACCEPTED'}])
    with pytest.raises(ValueError, match='checksum'):
        research.export_reason_report(tmp_path, output)


def test_same_publisher_reason_counts_pages_separately_from_independent_evidence():
    docs = [page(url, '<p>Bãi biển Mỹ Khê, phường An Hải, có cát trắng.</p>') for url in
            ['https://danangfantasticity.com/beach', 'https://danang.gov.vn/other']]
    result = research.evaluate(destination(), record(), {}, docs)
    assert result['evidence_summary']['WHITE_SAND'] == {'page_votes': 2, 'publisher_count': 1,
                                                       'independent_votes': 1, 'required_votes': 2}


def test_report_cli_export_is_offline_even_if_paid_mode_is_selected(tmp_path, monkeypatch, capsys):
    import json
    from scripts import run_destination_research as cli
    from pipelines.tripmind_de.province_crawl import save_json
    from pipelines.tripmind_de.text_utils import compute_payload_checksum
    save_json(tmp_path / 'reasons.json', [])
    save_json(tmp_path / 'manifest.json', {'research_count': 0, 'target_ids': [], 'files': {'reasons.json': compute_payload_checksum([])}})
    monkeypatch.delenv('BRAVE_SEARCH_API_KEY', raising=False)
    monkeypatch.setattr('sys.argv', ['run_destination_research', '--provider', 'brave', '--export-report', str(tmp_path)])
    monkeypatch.setattr(cli, 'execute_pipeline_attempt', lambda *a, **kw: pytest.fail('Report export requested DB/network'))
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'EXPORTED'


def test_tag_listing_with_mixed_homonymous_places_is_discovery_only():
    listing = page('https://thanhnien.vn/bien-my-khe-tags555360.html',
                   '<p>Bãi biển Mỹ Khê thuộc phường An Hải.</p><p>Bãi biển Mỹ Khê có cát trắng.</p>')
    other = page('https://baodanang.vn/my-khe', '<p>Bãi biển Mỹ Khê sở hữu dải cát trắng mịn, tại phường An Hải.</p>')
    result = research.evaluate(destination(), record(), {}, [listing, other])
    assert result['description'] is None
    assert 'DISCOVERY_ONLY' in result['reason_codes']
