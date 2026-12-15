"""Bounded URL discovery from public publisher/operator sites without a search API."""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

import httpx

from pipelines.tripmind_de.destination_research import Collector, _contains, _names, host, public_url, publisher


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
        result = {'origin': origin, 'indexes': [], 'entries': [], 'status': 'CHECKED'}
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

    def direct_candidates(self, target, source, seeds):
        candidates, checked = {}, set()
        for row in seeds:
            try:
                url = public_url(row['url'])
            except (KeyError, TypeError, ValueError):
                continue
            if host(url) in checked or not publisher(url, source):
                continue
            checked.add(host(url))
            document = self._discover_host(url)
            for entry in document['entries']:
                label = entry['title'] + ' ' + re.sub('[-_/]', ' ', unquote(urlsplit(entry['url']).path))
                if any(_contains(label, name) for name in _names(target, source)):
                    candidates.setdefault(entry['url'], entry)
            if len(checked) >= 2:
                break
        return {'status': 'DIRECT_SOURCES', 'retrieved_at': datetime.now(timezone.utc).isoformat(),
                'candidates': list(candidates.values())[:10]}
