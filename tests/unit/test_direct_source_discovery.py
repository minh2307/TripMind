"""Direct collection discovers URLs only and cannot spend search API credits."""
import httpx
import pytest

from pipelines.tripmind_de.direct_source_discovery import DirectCollector, parse_index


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


def test_free_discovery_obeys_robots_filters_off_host_and_never_calls_search(tmp_path):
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
