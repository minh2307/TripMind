"""Direct collection discovers URLs only and cannot spend search API credits."""
import httpx
import pytest

from pipelines.tripmind_de.direct_source_discovery import DirectCollector, parse_index
from pipelines.tripmind_de import direct_source_discovery as discovery


def target():
    return {'canonical_name': 'Bãi biển Mỹ Khê', 'category': 'BEACH'}


def source():
    return {'raw_payload': {'tags': {'natural': 'beach'}}}


def test_namespaced_sitemap_rss_and_atom_extract_only_links():
    for text in [
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://baodanang.vn/bien-my-khe</loc></url></urlset>',
        '<rss><channel><item><title>Bãi biển Mỹ Khê</title><link>https://baodanang.vn/bien-my-khe</link><description>not evidence</description></item></channel></rss>',
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Bãi biển Mỹ Khê</title><link href="https://baodanang.vn/bien-my-khe"/><summary>not evidence</summary></entry></feed>',
    ]:
        parsed = parse_index(text)
        assert parsed['entries'][0]['url'] == 'https://baodanang.vn/bien-my-khe'
        assert 'not evidence' not in str(parsed)
    assert parse_index('<sitemapindex><sitemap><loc>https://baodanang.vn/part.xml</loc></sitemap></sitemapindex>')['children'] == ['https://baodanang.vn/part.xml']
    for text in ['<!DOCTYPE a><rss/>', '<!ENTITY x "bad"><rss/>', '<html/>']:
        with pytest.raises(ValueError):
            parse_index(text)


def test_free_discovery_obeys_robots_filters_off_host_and_never_calls_search(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, 'SEARCH_SITES', ['https://baodanang.vn/'])
    def respond(request):
        assert request.url.host == 'baodanang.vn', 'A direct-source request escaped its approved host'
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nDisallow: /blocked\nSitemap: https://baodanang.vn/sitemap.xml\n')
        if request.url.path == '/':
            return httpx.Response(200, text='<link rel="alternate" type="application/rss+xml" href="/feed.xml"><title>News</title>', headers={'content-type': 'text/html'})
        if request.url.path == '/feed.xml':
            return httpx.Response(200, text='<rss><channel><item><title>Bãi biển Mỹ Khê</title><link>https://baodanang.vn/blocked</link></item></channel></rss>')
        if request.url.path == '/sitemap.xml':
            return httpx.Response(200, text='<sitemapindex><sitemap><loc>https://baodanang.vn/part.xml</loc></sitemap><sitemap><loc>https://127.0.0.1/secret</loc></sitemap></sitemapindex>')
        if request.url.path == '/part.xml':
            return httpx.Response(200, text='<urlset><url><loc>https://baodanang.vn/bien-my-khe</loc></url><url><loc>https://evil.example/bien-my-khe</loc></url></urlset>')
        pytest.fail('Unexpected source request: ' + request.url.path)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        result = collector.direct_candidates(target(), source(), [{'url': 'https://baodanang.vn/seed'}])
        assert result['status'] == 'DIRECT_SOURCES'
        assert [r['url'] for r in result['candidates']] == ['https://baodanang.vn/blocked', 'https://baodanang.vn/bien-my-khe']
        assert collector.fetch('https://baodanang.vn/blocked')['status'] == 'ROBOTS_DENIED'
        with pytest.raises(RuntimeError, match='search'):
            collector.search('anything')


def test_discovery_has_global_host_and_per_host_document_budgets(tmp_path):
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.path == '/':
            return httpx.Response(200, text='<title>Site</title>', headers={'content-type': 'text/html'})
        return httpx.Response(200, text='<sitemapindex>' + ''.join(f'<sitemap><loc>https://{request.url.host}/part{i}.xml</loc></sitemap>' for i in range(10)) + '</sitemapindex>')
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        for i in range(15):
            operator = {'raw_payload': {'tags': {'website': f'https://operator{i}.example/'}}}
            collector.direct_candidates(target(), operator, [{'url': f'https://operator{i}.example/'}])
    assert len(collector.hosts) == 12
    assert all(len(value['indexes']) <= 4 for value in collector.hosts.values())


@pytest.mark.parametrize('path', ['/sitemap.xml', '/', '/robots.txt'])
def test_off_host_redirect_is_blocked_before_any_unapproved_request(tmp_path, path):
    def respond(request):
        assert request.url.host == 'baodanang.vn', 'An off-host/search-service redirect was fetched'
        if request.url.path == path:
            return httpx.Response(302, headers={'location': 'https://api.search.brave.com/res/v1/web/search'})
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(200, text='<urlset/>')
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        result = collector._index('https://baodanang.vn' + path)
        assert result['status'] in {'INDEX_FAILED', 'ROBOTS_DENIED'}


def test_public_on_site_search_finds_two_publishers_without_approved_saved_urls(tmp_path):
    import json
    from urllib.parse import urlsplit
    queries = []
    def respond(request):
        assert request.url.host in {'baodanang.vn', 'thanhnien.vn'}
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.path == '/':
            action = {'@type': 'SearchAction', 'target': f'https://{request.url.host}/search?q={{search_term_string}}'}
            return httpx.Response(200, text='<script type="application/ld+json">' + json.dumps(action) + '</script>', headers={'content-type': 'text/html'})
        if request.url.path == '/sitemap.xml':
            return httpx.Response(200, text='<urlset/>')
        assert request.url.path == '/search'
        assert request.url.params['q'] == 'Bãi biển Mỹ Khê'
        queries.append(str(request.url))
        body = ''.join(f'<a href="/my-khe-{i}">Bãi biển Mỹ Khê — An Hải</a>' for i in range(3))
        body += '<a href="/bien-my-khe-tags555360.html">Bãi biển Mỹ Khê</a><a href="https://evil.example/my-khe">Bãi biển Mỹ Khê</a><p>SNIPPET_IS_NOT_EVIDENCE</p>'
        return httpx.Response(200, text='<article>' + body + '</article>', headers={'content-type': 'text/html'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        c = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        result = c.direct_candidates(target(), source(), [{'url': 'https://unapproved.example/place'}])
    assert len(queries) == 2 and len(result['candidates']) == 6
    assert {urlsplit(x['url']).hostname for x in result['candidates'][:2]} == {'baodanang.vn', 'thanhnien.vn'}
    assert len(result['diagnostics']) == 2 and all(x['status'] == 'OK' for x in result['diagnostics'])
    assert 'SNIPPET_IS_NOT_EVIDENCE' not in str(result)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Cached discovery made a request'))) as client:
        replay = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        assert replay.direct_candidates(target(), source(), [])['candidates'] == result['candidates']


def test_site_query_budget_is_durable_and_off_host_search_actions_are_not_followed(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(discovery, 'MAX_SITE_QUERIES', 1)
    requested = []
    def respond(request):
        requested.append(str(request.url))
        assert request.url.host in {'baodanang.vn', 'thanhnien.vn'}
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.path == '/':
            action = {'@type': 'SearchAction', 'target': 'https://api.search.brave.com/search?q={search_term_string}'}
            return httpx.Response(200, text='<script type="application/ld+json">' + json.dumps(action) + '</script>', headers={'content-type': 'text/html'})
        return httpx.Response(200, text='<urlset/>')
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        c = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        first = c.direct_candidates(target(), source(), [])
        assert not first['candidates']
        assert first['diagnostics'][0]['status'] == 'NO_QUERY_ENDPOINT'
    count = len(requested)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('Durable query budget was reset'))) as client:
        c = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        result = c.direct_candidates({**target(), 'canonical_name': 'Another place'}, source(), [])
        assert all(x['status'] == 'QUERY_BUDGET' for x in result['diagnostics'])
    assert len(requested) == count


def test_advertised_client_rendered_search_reads_public_same_site_html_results(tmp_path):
    import json
    def respond(request):
        assert request.url.host == 'thanhnien.vn'
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if request.url.path == '/':
            action = {'@type': 'SearchAction', 'target': 'https://thanhnien.vn/tim-kiem.htm?keywords={search_term_string}'}
            return httpx.Response(200, text='<script type="application/ld+json">' + json.dumps(action) + '</script>', headers={'content-type': 'text/html'})
        if request.url.path == '/sitemap.xml':
            return httpx.Response(200, text='<urlset/>')
        if request.url.path == '/tim-kiem.htm':
            return httpx.Response(200, text="<script>var api=function(){return '/api/search-news.htm?keywords=';};</script>", headers={'content-type': 'text/html'})
        assert request.url.path == '/api/search-news.htm'
        assert request.url.params['keywords'] == 'Bãi biển Mỹ Khê'
        return httpx.Response(200, json={'total': 1, 'html': '<a href="/bai-bien-my-khe.htm">Bãi biển Mỹ Khê</a><p>SNIPPET_NOT_EVIDENCE</p>'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        c = DirectCollector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        result = c._site_search('https://thanhnien.vn/', target(), source())
    assert result['status'] == 'OK'
    assert result['candidates'][0]['url'] == 'https://thanhnien.vn/bai-bien-my-khe.htm'
    assert result['result_url'].startswith('https://thanhnien.vn/api/search-news.htm?')
    assert 'SNIPPET_NOT_EVIDENCE' not in str(result)
