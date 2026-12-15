"""Bounded URL discovery from public publisher/operator sites without a search API."""
from __future__ import annotations

import re
import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from pipelines.tripmind_de.destination_research import Collector, _contains, _names, discovery_url, host, parse_document, public_url, publisher

SEARCH_SITES = ['https://baodanang.vn/', 'https://thanhnien.vn/']
MAX_SITE_QUERIES = 300


def parse_index(text):
    if len(text.encode('utf-8')) > 2_000_000 or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise ValueError('Unsafe or oversized discovery XML')
    root = ET.fromstring(text)
    kind = root.tag.rsplit('}', 1)[-1]
    if kind not in {'urlset', 'sitemapindex', 'rss', 'feed'}:
        raise ValueError('Unsupported discovery document')
    entries, children = [], []
    for item in root.iter():
        tag = item.tag.rsplit('}', 1)[-1]
        if tag not in {'url', 'sitemap', 'item', 'entry'}:
            continue
        values = {c.tag.rsplit('}', 1)[-1]: (c.text or '').strip() for c in item}
        if tag == 'sitemap':
            children.append(values.get('loc', ''))
        else:
            url = values.get('loc') or values.get('link', '')
            if tag == 'entry':
                url = next((c.get('href', '') for c in item if c.tag.rsplit('}', 1)[-1] == 'link'
                            and c.get('rel', 'alternate') == 'alternate'), '')
            if url:
                entries.append({'url': url, 'title': values.get('title', '')})
        if len(entries) + len(children) > 10000:
            raise ValueError('Discovery index exceeds entry budget')
    return {'entries': entries, 'children': children}


class DirectCollector(Collector):
    def __init__(self, root, client, resolve=None, sleep=time.sleep):
        super().__init__(root, client, resolve=resolve, sleep=sleep)
        self.hosts = {}
        self.site_query_count = len(list((self.root / 'site-searches').glob('*.json')))

    def search(self, query):
        raise RuntimeError('Direct-source mode cannot call a search API')

    def _get(self, url, *, robots=False, binary=False):
        return super()._get(url, robots=robots, allowed_host=host(url), binary=binary)

    def _index(self, url):
        path = self._path('indices', url)
        cached = self._read(path)
        if cached is not None:
            if cached.get('requested_url') != url:
                raise ValueError('Discovery cache identity differs from request')
            return cached
        value = {'requested_url': url, 'retrieved_at': datetime.now(timezone.utc).isoformat()}
        try:
            status, final, _, text = self._get(url)
            value.update(url=final, http_status=status)
            if status != 200:
                value['status'] = 'HTTP_ERROR'
            elif host(final) != host(url):
                value['status'] = 'OFF_HOST_REDIRECT'
            else:
                value.update(parse_index(text), status='OK')
        except PermissionError:
            value['status'] = 'ROBOTS_DENIED'
        except (httpx.HTTPError, ValueError, OSError, ET.ParseError) as error:
            value.update(status='INDEX_FAILED', error_type=type(error).__name__)
        return self._save(path, value)

    def _discover_host(self, seed):
        origin = urlunsplit(('https', urlsplit(seed).netloc, '', '', ''))
        if host(origin) in self.hosts:
            return self.hosts[host(origin)]
        if len(self.hosts) >= 12:
            return {'indexes': [], 'entries': [], 'status': 'HOST_BUDGET'}
        cache_path = self._path('host-discovery', origin)
        cached = self._read(cache_path)
        if cached is not None:
            if cached.get('origin') != origin:
                raise ValueError('Host discovery cache identity differs from request')
            self.hosts[host(origin)] = cached
            return cached
        homepage = self.fetch(origin + '/')
        robot = self.robots.get(origin)
        maps = robot.site_maps() if robot is not None else []
        queue = list(homepage.get('feeds', []))[:1] + list(maps or [origin + '/sitemap.xml'])[:1]
        templates = []
        for entity in homepage.get('entities', []):
            if entity.get('@type') != 'SearchAction':
                continue
            template = entity.get('target')
            template = template.get('urlTemplate') if isinstance(template, dict) else template
            if not isinstance(template, str) or template.count('{search_term_string}') != 1:
                continue
            probe = template.replace('{search_term_string}', 'tripmind')
            try:
                if '{' not in probe and '}' not in probe and host(public_url(probe)) == host(origin):
                    templates.append(template)
            except ValueError:
                continue
        result = {'origin': origin, 'indexes': [], 'entries': [], 'search_templates': templates[:1], 'status': 'CHECKED'}
        visited, child_count = set(), 0
        while queue and len(result['indexes']) < 4:
            candidate = queue.pop(0)
            try:
                url = public_url(urljoin(origin + '/', candidate))
            except (TypeError, ValueError):
                continue
            if host(url) != host(origin) or url in visited or urlsplit(url).path.lower().endswith('.gz'):
                continue
            visited.add(url)
            index = self._index(url)
            result['indexes'].append({'url': url, 'status': index['status']})
            if index['status'] != 'OK':
                continue
            for row in index['entries']:
                try:
                    entry_url = public_url(row['url'])
                except (TypeError, ValueError):
                    continue
                if host(entry_url) == host(origin):
                    result['entries'].append({**row, 'url': entry_url})
            for child in index['children']:
                if child_count >= 2:
                    break
                queue.append(child)
                child_count += 1
        self.hosts[host(origin)] = result
        self._save(cache_path, result)
        return result

    def _site_search(self, origin, target, source):
        query = target['canonical_name'].strip()[:160]
        path = self._path('site-searches', origin + '\n' + query)
        cached = self._read(path)
        if cached is not None:
            if cached.get('origin') != origin or cached.get('query') != query:
                raise ValueError('Site query cache identity differs from request')
            return cached
        value = {'origin': origin, 'query': query, 'candidates': [], 'status': 'QUERY_BUDGET',
                 'retrieved_at': datetime.now(timezone.utc).isoformat()}
        if self.site_query_count >= MAX_SITE_QUERIES:
            return value
        self.site_query_count += 1
        document = self._discover_host(origin)
        templates = document.get('search_templates', [])
        if not templates:
            return self._save(path, {**value, 'status': 'NO_QUERY_ENDPOINT'})
        url = public_url(templates[0].replace('{search_term_string}', quote(query, safe='')))
        value['requested_url'] = url
        try:
            status, final, content_type, text = self._get(url)
            value.update(http_status=status, url=final)
            if status != 200:
                value['status'] = 'HTTP_ERROR'
            else:
                # This public result URL is declared by the publisher's search page.
                if host(origin) == 'thanhnien.vn' and '/api/search-news.htm?keywords=' in text:
                    result_url = urljoin(origin, '/api/search-news.htm') + '?' + urlencode(
                        {'keywords': query, 'page': 1, 'author': 0, 'time': 0, 'zone': 0, 'type': 1, 'sort': 0})
                    value['result_url'] = result_url
                    result_status, _, _, payload = self._get(result_url)
                    value['result_http_status'] = result_status
                    if result_status != 200:
                        return self._save(path, {**value, 'status': 'HTTP_ERROR'})
                    data = json.loads(payload)
                    if not isinstance(data, dict) or not isinstance(data.get('html'), str):
                        raise ValueError('Unsupported public search response')
                    text, content_type = data['html'], 'text/html'
                entries = parse_index(text)['entries'] if 'xml' in content_type else parse_document(text)['link_candidates']
                found = {}
                for row in entries:
                    try:
                        candidate = public_url(urljoin(final, row['url']))
                    except (TypeError, ValueError):
                        continue
                    label = row.get('title', '') + ' ' + re.sub('[-_/]', ' ', unquote(urlsplit(candidate).path))
                    if (host(candidate) == host(origin) and not discovery_url(candidate) and urlsplit(candidate).path != urlsplit(url).path
                            and publisher(candidate, source) and any(_contains(label, n) for n in _names(target, source))):
                        found.setdefault(candidate, {'url': candidate, 'title': row.get('title', '')[:250]})
                value.update(status='OK' if found else 'NO_RESULTS', candidates=list(found.values())[:10])
        except PermissionError:
            value['status'] = 'ROBOTS_DENIED'
        except (httpx.HTTPError, ValueError, OSError, ET.ParseError) as error:
            value.update(status='SEARCH_FAILED', error_type=type(error).__name__)
        return self._save(path, value)

    def direct_candidates(self, target, source, seeds):
        candidates, checked, groups, diagnostics = {}, set(), [], []
        for origin in SEARCH_SITES:
            if not publisher(origin, source):
                continue
            query = self._site_search(origin, target, source)
            groups.append(query['candidates'])
            diagnostics.append({k: query[k] for k in ['origin', 'query', 'status']})
        for row in seeds:
            try:
                url = public_url(row['url'])
            except (KeyError, TypeError, ValueError):
                continue
            if host(url) in checked or not publisher(url, source):
                continue
            checked.add(host(url))
            document = self._discover_host(url)
            entries = []
            for entry in document['entries']:
                label = entry['title'] + ' ' + re.sub('[-_/]', ' ', unquote(urlsplit(entry['url']).path))
                if not discovery_url(entry['url']) and any(_contains(label, name) for name in _names(target, source)):
                    entries.append(entry)
            groups.append(entries)
            if len(checked) >= 2:
                break
        # Round-robin publishers so one result page cannot consume the article budget.
        for index in range(min(10, max((len(g) for g in groups), default=0))):
            for group in groups:
                if index < len(group):
                    candidates.setdefault(group[index]['url'], group[index])
        return {'status': 'DIRECT_SOURCES', 'retrieved_at': datetime.now(timezone.utc).isoformat(),
                'candidates': list(candidates.values())[:10], 'diagnostics': diagnostics}
