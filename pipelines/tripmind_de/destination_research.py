"""Bounded, resumable public research; only identity-grounded factual templates publish."""
from __future__ import annotations

import hashlib
import csv
import ipaddress
import json
import re
import socket
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from pipelines.tripmind_de.destination_enrichment import source_payload
from pipelines.tripmind_de.pdf_source import parse_pdf
from pipelines.tripmind_de.province_crawl import save_json
from pipelines.tripmind_de.text_utils import compute_payload_checksum, haversine_meters, normalize_vi_text

POLICY_VERSION = 5
USER_AGENT = 'TripMindAI-Research/0.1 (public destination fact verification)'
# Explicit publishers, not a blanket trust in .gov.vn or search-result titles.
PUBLISHERS = {
    'danangfantasticity.com': ('danang-government', 'OFFICIAL_TOURISM'),
    'danang.gov.vn': ('danang-government', 'OFFICIAL_TOURISM'),
    'hoianheritage.danang.gov.vn': ('danang-government', 'OFFICIAL_HERITAGE'),
    'hoianheritage.net': ('danang-government', 'OFFICIAL_HERITAGE'),
    'hoianworldheritage.org.vn': ('danang-government', 'OFFICIAL_HERITAGE'),
    'baodanang.vn': ('danang-press', 'NEWS'),
    'baoquangnam.vn': ('danang-press', 'NEWS'),
    'bvhttdl.gov.vn': ('culture-ministry', 'OFFICIAL_HERITAGE'),
    'dsvh.gov.vn': ('culture-ministry', 'OFFICIAL_HERITAGE'),
    'vietnamtourism.gov.vn': ('culture-ministry', 'OFFICIAL_TOURISM'),
    'vietnam.travel': ('culture-ministry', 'OFFICIAL_TOURISM'),
    'vnexpress.net': ('vnexpress', 'NEWS'),
    'tuoitre.vn': ('tuoitre', 'NEWS'),
    'thanhnien.vn': ('thanhnien', 'NEWS'),
    'dantri.com.vn': ('dantri', 'NEWS'),
    'vietnamplus.vn': ('vna', 'NEWS'),
    'vnanet.vn': ('vna', 'NEWS'),
}
EXCLUDED_HOSTS = {'dt.gov.vn', 'facebook.com', 'fb.com', 'instagram.com', 'youtube.com',
                  'mapcarta.com', 'tripadvisor.com', 'business.site', 'share.google', 'heyzine.com'}
# Patterns are predicates on subject-scoped text; output is original Vietnamese, never an article excerpt.
FACTS = [
    ('WHITE_SAND', {'BEACH'}, r'cat trang|white sand', 'Bãi biển có bờ cát trắng.'),
    ('CORAL', {'BEACH'}, r'ran san ho|coral reef', 'Khu vực có rạn san hô.'),
    ('SOURDOUGH', {'FOOD'}, r'sourdough|banh mi men tu nhien', 'Có bánh mì làm bằng men tự nhiên.'),
    ('WOOD_FIRED_PIZZA', {'FOOD'}, r'wood[ -]fired pizza|pizza nuong (?:bang )?lo cui', 'Có pizza nướng bằng lò củi.'),
    ('VIETNAMESE_FOOD', {'FOOD'}, r'mon viet nam|vietnamese (?:food|cuisine|dishes)', 'Thực đơn có các món Việt Nam.'),
    ('JAPANESE_FOOD', {'FOOD'}, r'mon nhat ban|japanese (?:food|cuisine|dishes)', 'Thực đơn có các món Nhật Bản.'),
    ('FRENCH_FOOD', {'FOOD'}, r'am thuc phap|french cuisine', 'Thực đơn có các món Pháp.'),
    ('EGG_COFFEE', {'FOOD'}, r'ca phe trung|egg coffee', 'Có phục vụ cà phê trứng.'),
    ('CRAFT_BEER', {'FOOD'}, r'bia thu cong|craft beer', 'Có phục vụ bia thủ công.'),
    ('POTTERY', {'CULTURE'}, r'nghe gom|gom thanh ha|pottery (?:craft|village)', 'Không gian giới thiệu nghề làm gốm.'),
    ('CHAM_BRICK', {'CULTURE'}, r'kien truc cham|cham architecture', 'Công trình mang kiến trúc Chăm.'),
    ('THREE_D_ART', {'CULTURE', 'ENTERTAINMENT'}, r'tranh 3d|3d (?:art|paintings)', 'Trưng bày tranh 3D tạo hiệu ứng thị giác.'),
    ('COTU_CULTURE', {'CULTURE'}, r'van hoa co tu|co tu culture', 'Địa điểm gắn với văn hóa Cơ Tu.'),
]
REASON_LABELS = {
    'EVIDENCE_ACCEPTED': 'Thông tin mới đã đủ căn cứ để cập nhật.',
    'PREVIOUS_CONFLICT_HOLD': 'Giữ chờ duyệt vì mâu thuẫn đã ghi nhận trước đó.',
    'SOURCE_CONFLICT': 'Nguồn có mâu thuẫn về danh tính, địa chỉ, tọa độ hoặc hoạt động.',
    'NO_APPROVED_SOURCE': 'Các URL ứng viên chưa thuộc nguồn được phép.',
    'NO_CANDIDATE_URL': 'Chưa có URL nguồn ứng viên cho địa điểm.',
    'PAGE_BUDGET': 'URL chưa được đọc vì đã đạt giới hạn trang của hồ sơ.',
    'NO_READABLE_APPROVED_SOURCE': 'Chưa đọc được nội dung từ nguồn được phép.',
    'UNAPPROVED_PUBLISHER': 'Nhà xuất bản chưa được phê duyệt cho hồ sơ này.',
    'ROBOTS_DENIED': 'Website không cho phép thu thập theo robots.txt.',
    'FETCH_FAILED': 'Không tải được trang trong giới hạn mạng/an toàn hiện tại.',
    'HTTP_ERROR': 'Website trả về mã HTTP không thành công.',
    'PDF_UNSUPPORTED': 'Nguồn là PDF; môi trường chạy chưa có trình đọc PDF.',
    'PDF_NEEDS_OCR': 'Trang PDF không có văn bản trích xuất được; cần OCR để kiểm tra.',
    'PDF_ENCRYPTED': 'PDF có mã hóa; không dùng làm bằng chứng.',
    'PDF_INVALID': 'Không đọc được cấu trúc PDF hợp lệ.',
    'PDF_SIZE_LIMIT': 'PDF vượt giới hạn kích thước tải.',
    'PDF_PAGE_LIMIT': 'PDF vượt giới hạn 40 trang của lần xử lý.',
    'PDF_TEXT_LIMIT': 'Văn bản PDF vượt ngân sách xử lý.',
    'PDF_RESOURCE_LIMIT': 'PDF vượt giới hạn thời gian hoặc tài nguyên xử lý.',
    'PDF_READER_UNAVAILABLE': 'Môi trường chạy chưa có thư viện đọc PDF.',
    'UNSUPPORTED_CONTENT': 'Định dạng nguồn chưa được hỗ trợ.',
    'EMPTY_CONTENT': 'Chưa trích xuất được nội dung bài viết.',
    'DEMO_OR_OSM_DERIVED': 'Nội dung minh họa hoặc dựa vào OSM, không là đối chứng độc lập.',
    'DISCOVERY_ONLY': 'Trang là danh mục/tìm kiếm; chỉ dùng tìm URL, không làm bằng chứng mô tả.',
    'NAME_NOT_CONFIRMED': 'Tiêu đề/đề mục chưa xác nhận đúng tên địa điểm.',
    'TYPE_OR_LOCALITY_NOT_CONFIRMED': 'Chưa xác nhận đúng loại địa điểm và vị trí/chi nhánh.',
    'ATTRIBUTED_SOURCE_NOT_INDEPENDENT': 'Trang dẫn lại nguồn khác, không tính là nguồn độc lập.',
    'UNSUPPORTED_FACT_CATEGORY': 'Chưa có bộ trích xuất thông tin cho loại địa điểm này.',
    'NO_SUPPORTED_FACT_FOUND': 'Trang chưa có nhóm thông tin mà bộ trích xuất hỗ trợ.',
    'FACT_ALREADY_RECORDED': 'Thông tin nhận diện được đã có trong mô tả.',
    'FACT_SENTENCE_NOT_GROUNDED': 'Có từ khóa nhưng chưa xác định được câu khẳng định đúng về địa điểm.',
    'SUPPORTED_FACT_FOUND': 'Có câu thông tin phù hợp; cần kiểm tra nguồn độc lập.',
    'INSUFFICIENT_INDEPENDENT_SOURCES': 'Có thông tin phù hợp nhưng chưa đủ nguồn độc lập.',
    'DISCOVERY_NO_RESULTS': 'Tìm kiếm trên website chưa trả URL phù hợp với tên địa điểm.',
    'DISCOVERY_NO_QUERY_ENDPOINT': 'Website chưa công bố địa chỉ tìm kiếm công khai phù hợp.',
    'DISCOVERY_QUERY_BUDGET': 'Đã đạt giới hạn truy vấn tìm nguồn của đợt chạy.',
    'DISCOVERY_HTTP_ERROR': 'Trang tìm kiếm của website trả mã HTTP lỗi.',
    'DISCOVERY_ROBOTS_DENIED': 'Website không cho phép đọc trang tìm kiếm theo robots.txt.',
    'DISCOVERY_SEARCH_FAILED': 'Không đọc được kết quả tìm kiếm công khai trong giới hạn an toàn.',
}


def host(url):
    return (urlsplit(url).hostname or '').lower().removeprefix('www.')


def discovery_url(url):
    return bool(re.search(r'/(?:tags?|search|search-results|tim-kiem)(?:/|\.html?$|$)|-tags?\d+\.html?$', urlsplit(url).path, re.I))


def public_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or re.search(r'[\s\\]', url)):
        raise ValueError('Only public HTTPS URLs without credentials are allowed')
    hostname = parsed.hostname.lower()
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        if '.' not in hostname or hostname.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('Non-public host') from None
    else:
        if not address.is_global:
            raise ValueError('Non-public IP address')
    return urlunsplit((parsed.scheme, parsed.netloc.lower(), parsed.path or '/', parsed.query, ''))


def publisher(url, source):
    hostname = host(url)
    if any(hostname == h or hostname.endswith('.' + h) for h in EXCLUDED_HOSTS):
        return None
    if hostname in PUBLISHERS:
        return PUBLISHERS[hostname]
    website = source_payload(source).get('tags', {}).get('website', '')
    if website.startswith('https://') and hostname == host(website):
        return ('operator:' + hostname, 'OFFICIAL_BUSINESS')
    return None


class _Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.title, self.blocks, self.links, self.structured, self.feeds, self.headings = [], [], [], [], [], []
        self.buffer, self.script = [], []
        self.anchor, self.link_candidates = None, []
        self.block_scope = 0

    def flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self.buffer)).strip()
        if text:
            self.blocks.append((self.block_scope, text[:4000]))
            if any(tag in {'h1', 'h2'} for tag, *_ in self.stack):
                self.headings.append((self.block_scope, text[:500]))
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        parent_scope = self.stack[-1][2] if self.stack else 0
        ignored = bool(self.stack and self.stack[-1][1]) or tag in {
            'style', 'noscript', 'nav', 'footer', 'aside', 'form', 'iframe', 'svg'
        } or (tag == 'header' and not parent_scope) or bool(re.search(r'related|recommend|sidebar|breadcrumb|cookie|newsletter', attrs.get('class', '') + ' ' + attrs.get('id', ''), re.I))
        if tag == 'script':
            ignored = True
        semantic_body = bool(re.search(r'(?:^|\s)(?:entry-content|article-body|post-content|article__body|detail-content|fck_detail)(?:\s|$)', attrs.get('class', '')))
        scope = max(parent_scope, 3 if semantic_body else 2 if tag == 'article' else 1 if tag == 'main' else 0)
        if tag in {'p', 'li', 'div', 'section', 'article', 'main', 'br', 'h1', 'h2', 'h3', 'h4'}:
            self.flush()
        self.block_scope = scope
        if tag == 'a' and not ignored and attrs.get('href'):
            self.links.append(attrs['href'])
            self.anchor = [attrs['href'], []]
        if tag == 'link' and attrs.get('rel', '').lower() == 'alternate' and attrs.get('type') in {'application/rss+xml', 'application/atom+xml'} and attrs.get('href'):
            self.feeds.append(attrs['href'])
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
            self.stack.append((tag, ignored, scope, attrs.get('type') == 'application/ld+json'))

    def handle_endtag(self, tag):
        if tag == 'a' and self.anchor:
            label = re.sub(r'\s+', ' ', ''.join(self.anchor[1])).strip()[:250]
            if label:
                self.link_candidates.append({'url': self.anchor[0], 'title': label})
            self.anchor = None
        if tag in {'p', 'li', 'div', 'section', 'article', 'main', 'h1', 'h2', 'h3', 'h4'}:
            self.flush()
        if tag == 'script' and self.script:
            try:
                self.structured.append(json.loads(''.join(self.script)))
            except ValueError:
                pass
            self.script = []
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                self.stack = self.stack[:index]
                break
        self.block_scope = self.stack[-1][2] if self.stack else 0

    def handle_data(self, data):
        if self.anchor and (not self.stack or not self.stack[-1][1]):
            self.anchor[1].append(data)
        if self.stack and self.stack[-1][0] == 'title':
            self.title.append(data)
        elif self.stack and self.stack[-1][0] == 'script' and self.stack[-1][3]:
            self.script.append(data)
        elif not self.stack or not self.stack[-1][1]:
            self.buffer.append(data)


def parse_document(html):
    parser = _Document()
    parser.feed(html)
    parser.flush()
    scope = max((level for level, _ in parser.blocks), default=0)
    blocks = list(dict.fromkeys(text for level, text in parser.blocks if level == scope))
    context = list(dict.fromkeys(text for level, text in parser.blocks if level > 0 or scope == 0))
    headings = list(dict.fromkeys(text for level, text in parser.headings if level > 0 or scope == 0))
    entities = []

    def walk(value):
        if isinstance(value, dict):
            if value.get('@type'):
                entities.append(value)
            for child in value.values():
                if isinstance(child, (dict, list)):
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    for structured in parser.structured:
        walk(structured)
    articles = [e for e in entities if e.get('@type') in ('Article', 'NewsArticle', 'BlogPosting')
                and isinstance(e.get('headline'), str) and isinstance(e.get('articleBody'), str)]
    if len(articles) == 1 and not blocks:
        article = articles[0]
        body = _Document()
        body.feed(article['articleBody'][:100_000])
        body.flush()
        blocks = [text for _, text in body.blocks]
        headings.append(article['headline'][:500])
    return {'title': ' '.join(parser.title).strip(), 'blocks': blocks[:400], 'entities': entities[:100],
            'context_blocks': context[:400], 'headings': headings[:50],
            'links': list(dict.fromkeys(parser.links))[:300], 'link_candidates': parser.link_candidates[:300],
            'feeds': list(dict.fromkeys(parser.feeds))[:10]}


def _contains(text, name):
    text, name = normalize_vi_text(text), normalize_vi_text(name)
    return bool(name) and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', text) is not None


def _names(target, source):
    tags = source_payload(source).get('tags', {})
    names = [target['canonical_name'], tags.get('name:vi', ''), tags.get('name:en', '')]
    if target['category'] == 'BEACH':
        names += [re.sub(r'^bai bien ', 'bien ', normalize_vi_text(n)) for n in names]
        core = re.sub(r'^(bai bien|bien)\s+', '', normalize_vi_text(target['canonical_name']))
        if len(core.split()) >= 2:
            names.append(core + ' beach')
    return [n for n in names if len(normalize_vi_text(n)) >= 5]


def _address(tags):
    street = re.sub(r'^(duong|d\.)\s+', '', normalize_vi_text(tags.get('addr:street', '')))
    number = normalize_vi_text(tags.get('addr:housenumber', ''))
    return number, street


def _page_identity(target, source, document, kind):
    names = _names(target, source)
    if not any(_contains(title, n) for title in [document['title'], *document.get('headings', [])] for n in names):
        return False, False, None
    blocks = list(dict.fromkeys(document.get('blocks', []) + document.get('context_blocks', [])))
    text = ' '.join(blocks)
    normalized = normalize_vi_text(text)
    tags = source_payload(source).get('tags', {})
    number, street = _address(tags)
    exact_address = bool(number and street and re.search(
        r'(?<![\w/])' + re.escape(number) + r'\s*[,–-]?\s*(?:duong\s+)?' + re.escape(street) + r'(?!\w)', normalized))
    matching_entities = [e for e in document.get('entities', []) if any(_contains(str(e.get('name', '')), n) for n in names)]
    nearby = False
    for entity in matching_entities:
        types = entity.get('@type', [])
        types = types if isinstance(types, list) else [types]
        if set(types) & {'Person', 'Hotel', 'City', 'AdministrativeArea'}:
            return False, False, 'PLACE_TYPE_CONFLICT'
        geo = entity.get('geo')
        if isinstance(geo, dict):
            try:
                latitude, longitude = float(geo['latitude']), float(geo['longitude'])
                distance = haversine_meters(target['latitude'], target['longitude'], latitude, longitude)
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    raise ValueError('Invalid coordinates')
            except (KeyError, TypeError, ValueError):
                return False, False, 'INVALID_COORDINATES'
            if distance > 500:
                return False, False, 'COORDINATE_CONFLICT'
            nearby = nearby or distance <= 150
        address = entity.get('address')
        if isinstance(address, dict) and number and street:
            address_text = normalize_vi_text(str(address.get('streetAddress', '')))
            if address_text and not (_contains(address_text, street) and re.match(re.escape(number) + r'(?!\w|/)', address_text)):
                return False, False, 'ADDRESS_CONFLICT'
    # A stated different house number on the same mapped street is a branch conflict.
    if number and street:
        numbers = re.findall(r'(?<![\w/])([0-9]+[a-z]?(?:[/–-][0-9a-z]+)*)\s*[,–-]?\s*(?:duong\s+)?' + re.escape(street) + r'(?!\w)', normalized)
        if any(n != number for n in numbers):
            return False, False, 'ADDRESS_OR_MULTIPLE_BRANCH_CONFLICT'
        # A chain's other address must not lend branch-specific facts to this point.
        stated_streets = re.findall(r'(?<![\w/])\d+[a-z]?(?:[/–-]\d+)*\s+(?:duong\s+)?((?:[A-ZĐ][\wÀ-ỹ]*\s+){1,4}[A-ZĐ][\wÀ-ỹ]*)', text)
        if any(not _contains(s, street) for s in stated_streets):
            return False, False, 'MULTIPLE_BRANCH_ADDRESSES'
        branch_addresses = re.findall(r'\b(?:tai|dia chi|address|at)\s*:?\s*(\d+[a-z]?(?:[/–-]\d+)*\s+(?:[a-z]+\s+){1,4}[a-z]+)', normalized)
        if any(not re.match(re.escape(number) + r'(?![\w/])', a) or not _contains(a, street) for a in branch_addresses):
            return False, False, 'MULTIPLE_BRANCH_ADDRESSES'
    subject_blocks = [b for b in blocks if any(_contains(b, n) for n in names)]
    operation_blocks = blocks if kind == 'OFFICIAL_BUSINESS' else subject_blocks
    # Accent stripping confuses “Đông của” with “đóng cửa”; travel directions are not relocations.
    if any(re.search(r'\b(?:đóng cửa|ngừng hoạt động|tạm nghỉ|chuyển địa chỉ|đã chuyển đến|di dời|closed|relocated|moved to)\b', b, re.I) for b in operation_blocks):
        return False, False, 'OPERATION_CONFLICT'
    if target['category'] == 'FOOD':
        type_ok = bool(re.search(r'\b(restaurant|cafe|coffee|bakery|pizzeria|eatery|nha hang|quan an|ca phe|banh mi|bar)\b', normalize_vi_text(document['title'] + ' ' + ' '.join(subject_blocks))))
        return type_ok and (exact_address or nearby), kind == 'OFFICIAL_BUSINESS' and (exact_address or nearby), None
    locality = re.sub(r'^(phuong|xa|thi tran)\s+', '', normalize_vi_text(target['locality']))
    type_pattern = {
        'BEACH': r'\b(bien|beach)\b', 'MOUNTAIN': r'\b(nui|dinh|mountain|peak|ridge)\b',
        'CULTURE': r'\b(bao tang|museum|di tich|tuong|memorial|thap|tower|temple|dinh|nghia trang|gallery|lang|gom|cong vien)\b',
        'ENTERTAINMENT': r'\b(park|cong vien|khu vui choi|art|tranh)\b',
    }.get(target['category'], r'(?!)')
    named_locality = any(_contains(b, locality) for b in subject_blocks)
    type_ok = bool(re.search(type_pattern, normalize_vi_text(document['title'] + ' ' + ' '.join(subject_blocks))))
    return type_ok and (exact_address or nearby or named_locality), kind == 'OFFICIAL_BUSINESS' and (exact_address or nearby), None


def _supporting_sentence(block, names, pattern, target, source):
    """Accept a closed predicate grammar; co-occurrence is not semantic grounding."""
    normalized = normalize_vi_text(block)
    tags = source_payload(source).get('tags', {})
    number, street = _address(tags)
    locations = [target['locality'], re.sub(r'^(Phường|Xã) ', '', target['locality']),
                 tags.get('addr:city', ''), tags.get('addr:province', '')]
    if 'Đà Nẵng' in target['description']:
        locations.append('Đà Nẵng')
    if number and street:
        locations.append(number + ' ' + street)
    alternatives = '|'.join(re.escape(normalize_vi_text(v)) for v in sorted(locations, key=len, reverse=True) if v)
    location = r'(?:\s*[,–-]?\s*(?:(?:tai|o|thuoc|nam tai|nam o|in|at|located in)\s+)?(?:' + alternatives + r')(?!\w)\s*[,–-]?\s*)'
    predicate = r'(?:la (?:nha hang|quan ca phe|tiem banh)\s+)?(?:co|co phuc vu|phuc vu|so huu|noi bat voi|voi|has|features|serves|offers)\s+(?:(?:cac|nhieu|nhung|bo|dai|bai|bread made with)\s+){0,2}'
    for sentence in re.split(r'[.!?;\n]+', normalized):
        sentence = sentence.strip()
        match = re.search(pattern, sentence)
        if not match or re.search(r'\b(khong(?! gian\b)|chua|ngung|tung|truoc day|da tung|not|no|without|formerly|used to|discontinued|stopped|tin don|bac bo|dinh chinh|sai su that|gia dinh|neu)\b', sentence):
            continue
        # Unknown trailing clauses can change ownership, time or polarity: leave them for review.
        suffix = sentence[match.end():].strip()
        suffix = re.sub(r'^(?:min(?: trai dai)?|trai dai)\b', '', suffix).strip()
        natural_suffix = re.fullmatch(r'(?:min(?: trai dai)?|trai dai)?\s*(?:,\s*(?:lan nuoc|mat nuoc|khong gian)\b[^.!?;]*)?', suffix)
        if suffix and not natural_suffix and not re.fullmatch(location + r'{1,3}', suffix):
            continue
        for name in names:
            subject = re.search(r'(?<!\w)' + re.escape(normalize_vi_text(name)) + r'(?!\w)', sentence)
            if not subject or subject.end() > match.start():
                continue
            prefix = sentence[:subject.start()].strip()
            if prefix not in {'', 'tai', 'o'} and not re.fullmatch(r'duoc (?:biet den|menh danh)[^,]{0,200},', prefix):
                continue
            bridge = sentence[subject.end():match.start()]
            if re.fullmatch(location + r'{0,3}\s*[,–-]?\s*' + predicate, bridge):
                return sentence.strip()
    return None


def _explain(result, primary, diagnostics):
    codes = list(dict.fromkeys([primary] + [code for row in diagnostics for code in row['reason_codes']]))
    return {**result, 'primary_reason': primary, 'reason_label': REASON_LABELS[primary],
            'reason_codes': codes, 'diagnostics': diagnostics}


def evaluate(target, source, previous, pages):
    result = {'destination_id': target['id'], 'name': target['canonical_name'], 'description': None,
              'decision': 'CANDIDATE_ONLY', 'identity_basis': 'No independently grounded new fact.',
              'wikidata_match_accepted': False, 'sources': [], 'automation_policy': POLICY_VERSION, 'evidence_summary': {}}
    if previous.get('decision') == 'IDENTITY_OR_OPERATION_REVIEW':
        audit = [{'url': p['url'], 'status': p.get('status'), 'identity_confirmed': None,
                  'supported_facts': [], 'reason_codes': ['PREVIOUS_CONFLICT_HOLD']} for p in pages]
        return _explain({**result, 'decision': 'IDENTITY_OR_OPERATION_REVIEW', 'identity_basis': previous['identity_basis']},
                        'PREVIOUS_CONFLICT_HOLD', audit)
    pages = [scoped for document in pages for scoped in (
        [{**document, **page, 'url': document['url'] + '#page=' + str(page['page_number'])}
         for page in document['pdf_pages']] if document.get('status') == 'OK' and document.get('pdf_pages') else [document])]
    votes, conflicts = {}, []
    diagnostics = []
    names = _names(target, source)
    for document in pages:
        group = publisher(document['url'], source)
        audit = {'url': document['url'], 'status': document.get('status'), 'identity_confirmed': False,
                 'supported_facts': [], 'reason_codes': []}
        if document.get('page_number'):
            audit['page_number'] = document['page_number']
        diagnostics.append(audit)
        if document.get('status') != 'OK':
            status = document.get('status', 'FETCH_FAILED')
            code = 'PDF_UNSUPPORTED' if status == 'UNSUPPORTED_CONTENT' and 'pdf' in document.get('content_type', '') else status
            audit['reason_codes'].append(code if code in REASON_LABELS else 'FETCH_FAILED')
            continue
        if not group:
            audit['reason_codes'].append('UNAPPROVED_PUBLISHER')
            continue
        if discovery_url(document['url']) or any(e.get('@type') in ('CollectionPage', 'SearchResultsPage') for e in document.get('entities', [])):
            audit['reason_codes'].append('DISCOVERY_ONLY')
            continue
        group_id, kind = group
        body_text = normalize_vi_text(' '.join(document.get('blocks', [])))
        text = normalize_vi_text(' '.join(document.get('blocks', []) + document.get('context_blocks', [])))
        if not text:
            audit['reason_codes'].append('EMPTY_CONTENT')
            continue
        if re.search(r'so lieu minh hoa|demo(?:nstration)? data|sample data|openstreetmap|map data.*osm', text):
            audit['reason_codes'].append('DEMO_OR_OSM_DERIVED')
            continue
        identity, operator, conflict = _page_identity(target, source, document, kind)
        audit['identity_confirmed'] = identity
        if conflict:
            conflicts.append({'url': document['url'], 'reason': conflict})
            audit['reason_codes'].append('SOURCE_CONFLICT')
            audit['conflict'] = conflict
        if re.search(r'\b(?:nguon|source)\s*:|\b(?:trich tu|dan lai|according to|courtesy|reprinted|theo cong|theo bao)\b', text) or any(
                other in text for other in PUBLISHERS if other != host(document['url'])):
            audit['reason_codes'].append('ATTRIBUTED_SOURCE_NOT_INDEPENDENT')
            continue
        if not identity:
            titles = [document['title'], *document.get('headings', [])]
            named = any(_contains(title, n) for title in titles for n in names)
            audit['reason_codes'].append('TYPE_OR_LOCALITY_NOT_CONFIRMED' if named else 'NAME_NOT_CONFIRMED')
            continue
        category_facts = [f for f in FACTS if target['category'] in f[1]]
        keywords = False
        if not category_facts:
            audit['reason_codes'].append('UNSUPPORTED_FACT_CATEGORY')
        for fact, categories, pattern, sentence in FACTS:
            if target['category'] not in categories or not re.search(pattern, body_text):
                continue
            keywords = True
            if re.search(pattern, normalize_vi_text(target['description'])):
                audit['reason_codes'].append('FACT_ALREADY_RECORDED')
                continue
            for block in document.get('blocks', []):
                sentence_text = _supporting_sentence(block, names, pattern, target, source)
                if sentence_text is None:
                    continue
                votes.setdefault(fact, []).append({'url': document['url'], 'kind': kind, 'publisher': group_id,
                    'operator_exact_identity': operator, 'facts': [sentence], 'access': 'PAGE_READ',
                    'retrieved_at': document['retrieved_at'], 'page_checksum': compute_payload_checksum(document),
                    'subject_text': sentence_text, 'sentence': sentence})
                if document.get('page_number'):
                    votes[fact][-1].update(page_number=document['page_number'], pdf_sha256=document['pdf_sha256'])
                audit['supported_facts'].append(fact)
                break
            else:
                audit['reason_codes'].append('FACT_SENTENCE_NOT_GROUNDED')
        if audit['supported_facts']:
            audit['reason_codes'].append('SUPPORTED_FACT_FOUND')
        elif category_facts and not keywords:
            audit['reason_codes'].append('NO_SUPPORTED_FACT_FOUND')
    if conflicts:
        return _explain({**result, 'decision': 'IDENTITY_OR_OPERATION_REVIEW',
                         'identity_basis': 'New source conflicts require human review.', 'conflicts': conflicts},
                        'SOURCE_CONFLICT', diagnostics)
    for fact, evidence in votes.items():
        independent = []
        for candidate in evidence:
            if any(candidate['publisher'] == old['publisher'] or SequenceMatcher(None, candidate['subject_text'], old['subject_text']).ratio() >= .82 for old in independent):
                continue
            independent.append(candidate)
        strong = next((e for e in evidence if e['operator_exact_identity']), None)
        result['evidence_summary'][fact] = {'page_votes': len(evidence),
            'publisher_count': len({e['publisher'] for e in evidence}),
            'independent_votes': len(independent), 'required_votes': 1 if strong else 2}
        accepted = [strong] if strong else independent[:2] if len(independent) >= 2 else []
        if accepted:
            sources = [{k: v for k, v in e.items() if k not in {'subject_text', 'sentence', 'operator_exact_identity'}} for e in accepted]
            return _explain({**result, 'decision': 'PLACE_CORROBORATED', 'description': target['description'].rstrip() + ' ' + accepted[0]['sentence'],
                    'identity_basis': 'Exact mapped operator identity.' if strong else 'Matching subject/type/locality and two independent publishers.',
                    'reviewed_at': max(e['retrieved_at'] for e in accepted), 'sources': sources, 'fact_id': fact},
                            'EVIDENCE_ACCEPTED', diagnostics)
    if votes:
        primary = 'INSUFFICIENT_INDEPENDENT_SOURCES'
    else:
        codes = {code for row in diagnostics for code in row['reason_codes']}
        primary = next((code for code in ['FACT_SENTENCE_NOT_GROUNDED', 'FACT_ALREADY_RECORDED',
            'NO_SUPPORTED_FACT_FOUND', 'UNSUPPORTED_FACT_CATEGORY', 'TYPE_OR_LOCALITY_NOT_CONFIRMED',
            'NAME_NOT_CONFIRMED', 'ATTRIBUTED_SOURCE_NOT_INDEPENDENT', 'DEMO_OR_OSM_DERIVED', 'EMPTY_CONTENT', 'DISCOVERY_ONLY'] if code in codes),
            'NO_READABLE_APPROVED_SOURCE')
    return _explain(result, primary, diagnostics)


def pending_scope(targets, previous_reviews, ledger):
    targets_by_id = {t['id']: t for t in targets}
    prior = {r['destination_id']: r for r in previous_reviews}
    candidates = {r['destination_id']: r for r in ledger}
    if len(prior) != len(previous_reviews) or len(candidates) != len(ledger):
        raise ValueError('Duplicate destination identities')
    pending = {identifier for identifier, row in prior.items() if row.get('description') is None
               and row.get('decision') != 'PRESERVE_PREVIOUS_REVIEW'}
    if not pending <= candidates.keys() or not prior.keys() <= targets_by_id.keys():
        raise ValueError('Research must cover exactly the previous unresolved identities')
    if any(identifier not in targets_by_id or row['name'] != targets_by_id[identifier]['canonical_name'] for identifier, row in candidates.items()):
        raise ValueError('Candidate identity differs from frozen targets')
    if any(prior[i]['name'] != targets_by_id[i]['canonical_name'] for i in prior):
        raise ValueError('Previous review identity differs from frozen targets')
    return [candidates[i] for i in sorted(pending)]


class Collector:
    def __init__(self, root, client, resolve=None, sleep=time.sleep, search_api_key=None, retry_failed_searches=False):
        self.root, self.client, self.sleep = Path(root), client, sleep
        self.resolve = resolve or (lambda hostname: [r[4][0] for r in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)])
        self.last_request = 0
        self.robots = {}
        self.search_api_key = search_api_key
        self.retry_failed_searches = retry_failed_searches

    def _path(self, kind, value):
        return self.root / kind / (hashlib.sha256(value.encode()).hexdigest() + '.json')

    def _read(self, path):
        if not path.exists():
            return None
        envelope = json.loads(path.read_text())
        if compute_payload_checksum(envelope['value']) != envelope['checksum']:
            raise ValueError('Research cache checksum changed')
        return envelope['value']

    def _save(self, path, value):
        save_json(path, {'value': value, 'checksum': compute_payload_checksum(value)})
        return value

    def _get(self, url, *, robots=False, allowed_host=None, binary=False):
        for _ in range(5):
            url = public_url(url)
            addresses = self.resolve(urlsplit(url).hostname)
            if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
                raise ValueError('DNS resolved to non-public address')
            if not robots and not self._allowed(url):
                raise PermissionError('ROBOTS_DENIED')
            self.sleep(max(0, 1.0 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            with self.client.stream('GET', url, follow_redirects=False, headers={'User-Agent': USER_AGENT}, timeout=15) as response:
                if response.is_redirect:
                    redirect = urljoin(url, response.headers['location'])
                    if allowed_host is not None and host(redirect) != allowed_host:
                        raise ValueError('Direct sources cannot follow an off-host redirect')
                    url = redirect
                    continue
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > 2_000_000:
                        raise ValueError('Page exceeds research size limit')
                    chunks.append(chunk)
                data = b''.join(chunks)
                return response.status_code, str(response.url), response.headers.get('content-type', ''), data if binary else data.decode(response.encoding or 'utf-8', errors='replace')
        raise ValueError('Too many redirects')

    def _allowed(self, url):
        origin = urlunsplit(('https', urlsplit(url).netloc, '', '', ''))
        if origin not in self.robots:
            path = self._path('robots', origin)
            value = self._read(path)
            if value is None:
                try:
                    status, _, _, text = self._get(origin + '/robots.txt', robots=True)
                    value = {'origin': origin, 'status': status, 'text': text, 'retrieved_at': datetime.now(timezone.utc).isoformat()}
                except (httpx.HTTPError, ValueError, OSError):
                    value = {'origin': origin, 'status': 0, 'text': ''}
                self._save(path, value)
            if value.get('origin') != origin:
                raise ValueError('Robots cache identity differs from request')
            parser = RobotFileParser()
            parser.parse(value['text'].splitlines() if value['status'] == 200 else ['User-agent: *', 'Disallow: /'] if value['status'] not in {404, 410} else [])
            self.robots[origin] = parser
        return self.robots[origin].can_fetch(USER_AGENT, url)

    def fetch(self, url):
        url = public_url(url)
        path = self._path('pages', url)
        cached = self._read(path)
        if cached is not None:
            if cached.get('requested_url') != url:
                raise ValueError('Page cache identity differs from request')
            if cached.get('pdf_file'):
                _verify_binary(self.root, cached['pdf_file'], cached['pdf_sha256'])
            return cached
        result = {'url': url, 'requested_url': url, 'retrieved_at': datetime.now(timezone.utc).isoformat()}
        try:
            status, final, content_type, data = self._get(url, binary=True)
            result.update(url=final, http_status=status, content_type=content_type)
            if status != 200:
                result['status'] = 'HTTP_ERROR'
            elif 'pdf' in content_type.lower() or data.startswith(b'%PDF-'):
                raw = self._path('pdfs', url).with_suffix('.pdf')
                checksum = hashlib.sha256(data).hexdigest()
                if raw.exists():
                    _verify_binary(self.root, str(raw.relative_to(self.root)), checksum)
                else:
                    raw.parent.mkdir(parents=True, exist_ok=True)
                    raw.write_bytes(data)
                result.update(pdf_file=raw.relative_to(self.root).as_posix(), pdf_sha256=checksum, **parse_pdf(data))
            elif 'html' not in content_type.lower():
                result['status'] = 'UNSUPPORTED_CONTENT'
            else:
                text = httpx.Response(200, content=data, headers={'content-type': content_type}).text
                result.update(parse_document(text), status='OK')
        except PermissionError:
            result['status'] = 'ROBOTS_DENIED'
        except (httpx.HTTPError, ValueError, OSError) as error:
            result.update(status='FETCH_FAILED', error_type=type(error).__name__)
        return self._save(path, result)

    def search(self, query):
        path = self._path('searches', ('brave:' if self.search_api_key else 'bing:') + query)
        cached = self._read(path)
        if cached is not None:
            if cached.get('query') != query:
                raise ValueError('Search cache identity differs from request')
            if cached.get('status') != 'SEARCH_FAILED' or not self.retry_failed_searches:
                return cached
        result = {'query': query, 'retrieved_at': datetime.now(timezone.utc).isoformat(), 'candidates': []}
        try:
            if self.search_api_key:
                # API authentication stays in a header; no redirects or credential-bearing URLs.
                self.sleep(max(0, 1.0 - (time.monotonic() - self.last_request)))
                self.last_request = time.monotonic()
                response = self.client.get('https://api.search.brave.com/res/v1/web/search',
                    params={'q': query, 'count': 10}, headers={'X-Subscription-Token': self.search_api_key, 'User-Agent': USER_AGENT},
                    timeout=15, follow_redirects=False)
                response.raise_for_status()
                rows = response.json().get('web', {}).get('results', [])
                result['candidates'] = [{'title': r['title'], 'url': r['url']} for r in rows[:10]]
                result['status'] = 'OK'
                return self._save(path, result)
            status, _, _, text = self._get('https://www.bing.com/search?' + urlencode({'format': 'rss', 'q': query}))
            if status != 200 or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
                raise ValueError('Search did not return safe RSS')
            rss = ET.fromstring(text)
            if rss.tag != 'rss':
                raise ValueError('Search did not return RSS')
            result['candidates'] = [{'title': i.findtext('title', ''), 'url': i.findtext('link', '')} for i in rss.findall('./channel/item')[:10]]
            result['status'] = 'OK'
        except (httpx.HTTPError, ValueError, OSError, PermissionError, ET.ParseError, KeyError, TypeError) as error:
            result.update(status='SEARCH_FAILED', error_type=type(error).__name__)
            if isinstance(error, httpx.HTTPStatusError):
                result['http_status'] = error.response.status_code
        return self._save(path, result)


def _verify_binary(root, name, checksum):
    path = Path(root) / name
    if not path.resolve().is_relative_to(Path(root).resolve()) or hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
        raise ValueError('PDF evidence checksum changed')


def load_research(root, previous_manifest):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_text())
    if (manifest['policy_version'] not in {3, 4, POLICY_VERSION}
            or manifest['previous_manifest_checksum'] != compute_payload_checksum(previous_manifest)):
        raise ValueError('Research belongs to a different previous preparation or policy')
    for name, checksum in manifest['files'].items():
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()) or compute_payload_checksum(json.loads(path.read_text())) != checksum:
            raise ValueError('Research evidence checksum changed')
    for name, checksum in manifest.get('binary_files', {}).items():
        _verify_binary(root, name, checksum)
    return manifest


def export_reason_report(root, output):
    """Render a review CSV from the checksum-frozen reason report, without network/DB."""
    root, output = Path(root), Path(output)
    manifest = json.loads((root / 'manifest.json').read_text())
    rows = json.loads((root / 'reasons.json').read_text())
    if compute_payload_checksum(rows) != manifest['files'].get('reasons.json'):
        raise ValueError('Reason report checksum changed')
    ids = [r['destination_id'] for r in rows]
    if len(ids) != len(set(ids)) or len(ids) != manifest['research_count'] or set(ids) != set(manifest['target_ids']):
        raise ValueError('Reason report differs from frozen research scope')
    if output.suffix.lower() != '.csv':
        raise ValueError('Review export must use a CSV output path')
    columns = ['destination_id', 'name', 'decision', 'primary_reason', 'reason_label', 'reason_codes',
               'identity_basis', 'description', 'source_urls', 'page_status_counts', 'skipped_candidate_counts']
    with output.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            values = {}
            for key in columns:
                value = row.get(key)
                value = json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value or '')
                values[key] = "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value
            writer.writerow(values)
    return len(rows)


def collect_research(previous_root, ledger, root, collector, progress=print, discovery=None,
                     previous_decisions=None, require_search_success=False, on_decision=None,
                     provider=None, source_catalog=None):
    from pipelines.tripmind_de.enrichment_job import load_prepared

    root, previous_root = Path(root), Path(previous_root)
    previous = load_prepared(previous_root)
    if not (previous_root / 'result.json').exists():
        raise ValueError('Previous preparation has not been published')
    targets = json.loads((previous_root / 'targets.json').read_text())
    records = json.loads((previous_root / 'records.json').read_text())
    prior_reviews = json.loads((previous_root / 'reviews.json').read_text())
    scope = pending_scope(targets, prior_reviews, ledger)
    previous_decisions = previous_decisions if previous_decisions is not None else []
    held = {r['destination_id']: r for r in previous_decisions}
    target_names = {t['id']: t['canonical_name'] for t in targets}
    catalog = {r['destination_id']: r for r in source_catalog or []}
    if len(catalog) != len(source_catalog or []) or any(target_names.get(i) != r['name'] for i, r in catalog.items()):
        raise ValueError('Source catalog differs from frozen identities')
    if provider not in {None, 'direct', 'brave'} or (provider == 'direct' and (discovery is not None or require_search_success)):
        raise ValueError('Direct sources cannot depend on API or connected search results')
    if len(held) != len(previous_decisions) or any(target_names.get(i) != r['name'] for i, r in held.items()):
        raise ValueError('Previous research decisions differ from frozen identities')
    if require_search_success and (not collector.search_api_key or discovery is not None):
        raise ValueError('Scheduled discovery requires a search API key and direct API searches')
    discovered = {r['destination_id']: r for r in discovery or []}
    if discovery is not None and (len(discovered) != len(discovery)
            or set(discovered) != {r['destination_id'] for r in scope}
            or any(discovered[r['destination_id']]['name'] != r['name'] for r in scope)):
        raise ValueError('Connected discovery requires exact unresolved identity coverage')
    binding = {'policy_version': POLICY_VERSION, 'previous_manifest_checksum': compute_payload_checksum(previous),
               'ledger_checksum': compute_payload_checksum(ledger), 'target_ids': [r['destination_id'] for r in scope],
               'discovery_checksum': compute_payload_checksum(discovery)}
    if previous_decisions or require_search_success:
        binding.update(previous_decisions_checksum=compute_payload_checksum(previous_decisions),
                       require_search_success=require_search_success)
    if provider is not None:
        binding.update(provider=provider, source_catalog_checksum=compute_payload_checksum(source_catalog))
    root.mkdir(parents=True, exist_ok=True)
    if (root / 'binding.json').exists():
        if json.loads((root / 'binding.json').read_text()) != binding:
            raise ValueError('Research cache belongs to different frozen inputs')
    else:
        save_json(root / 'binding.json', binding)
    if (root / 'manifest.json').exists():
        return load_research(root, previous)
    by_id = {t['id']: t for t in targets}
    by_source = {(r['source_name'], r['source_record_id']): r for r in records}
    prior = {r['destination_id']: r for r in prior_reviews}
    decisions = []
    for row in scope:
        identifier = row['destination_id']
        target = dict(by_id[identifier])
        source = by_source[(target['primary_source'], target['primary_source_record_id'])]
        profile = source_payload(source)['tripmind_enrichment']
        target['description'] = profile['description']
        tags = source_payload(source).get('tags', {})
        address = ' '.join(tags.get(k, '') for k in ('addr:housenumber', 'addr:street', 'addr:city'))
        query = f'"{target["canonical_name"]}" {address or target["locality"]} Đà Nẵng Quảng Nam'
        seeds = list(catalog.get(identifier, {}).get('candidates', [])) + list(row.get('candidates', []))
        website = tags.get('website', '')
        if website:
            seeds.insert(0, {'title': 'Mapped operator website', 'url': website})
        if provider == 'direct':
            search = collector.direct_candidates(target, source, seeds)
        else:
            search = {**discovered[identifier], 'status': 'CONNECTED_SEARCH'} if identifier in discovered else collector.search(query[:240])
        if require_search_success and search['status'] != 'OK':
            raise RuntimeError('Search API unavailable; publication blocked')
        preferred = []
        if provider == 'direct':
            if website:
                preferred.append({'url': website, 'title': 'Mapped operator website'})
            pdf_seeds = {}
            for entry in seeds:
                try:
                    pdf_url = public_url(entry['url'])
                except (ValueError, TypeError):
                    continue
                if publisher(pdf_url, source) and (urlsplit(pdf_url).path.lower().endswith('.pdf') or re.search(r'[?&]download=1(?:&|$)', pdf_url)):
                    pdf_seeds.setdefault(pdf_url, {**entry, 'url': pdf_url})
                if len(pdf_seeds) == 2:
                    break
            preferred.extend(pdf_seeds.values())
        candidates = preferred + search['candidates'] + seeds
        urls, documents, skipped = [], [], []
        for candidate in candidates:
            try:
                url = public_url(candidate['url'])
            except (ValueError, TypeError):
                continue
            if url in urls:
                continue
            urls.append(url)
            if not publisher(url, source):
                skipped.append({'url': url, 'status': 'UNAPPROVED_PUBLISHER'})
                continue
            if discovery_url(url):
                skipped.append({'url': url, 'status': 'DISCOVERY_ONLY'})
                continue
            if len(documents) >= 6:
                skipped.append({'url': url, 'status': 'PAGE_BUDGET'})
                continue
            document = collector.fetch(url)
            documents.append(document)
        # Follow a bounded set of same-host operator pages, without trusting their claims of identity.
        for document in list(documents):
            if len(documents) >= 8 or document.get('status') != 'OK' or host(document['url']) != host(website):
                continue
            for link in document.get('links', []):
                if len(documents) >= 8:
                    break
                try:
                    url = public_url(urljoin(document['url'], link))
                except ValueError:
                    continue
                if (host(url) == host(website) and url not in urls
                        and re.search(r'about|gioi-thieu|menu|thuc-don|location|contact|lien-he', urlsplit(url).path, re.I)
                        and not urlsplit(url).path.lower().endswith(('.pdf', '.jpg', '.png'))):
                    urls.append(url)
                    documents.append(collector.fetch(url))
        previous_review = prior[identifier]
        if held.get(identifier, {}).get('decision') == 'IDENTITY_OR_OPERATION_REVIEW':
            previous_review = held[identifier]
        decision = evaluate(target, source, previous_review, documents)
        if decision['decision'] == 'CANDIDATE_ONLY' and not documents:
            primary = 'NO_APPROVED_SOURCE' if skipped else 'NO_CANDIDATE_URL'
            decision = _explain(decision, primary, decision['diagnostics'])
        decision['reason_codes'] = list(dict.fromkeys(decision['reason_codes'] + [r['status'] for r in skipped]))
        discovery_diagnostics = search.get('diagnostics', [])
        decision['reason_codes'] = list(dict.fromkeys(decision['reason_codes'] + ['DISCOVERY_' + d['status'] for d in discovery_diagnostics if d['status'] != 'OK']))
        decision.update(query=query[:240], search_status=search['status'], candidates_discovered=len(search['candidates']),
                        discovery_diagnostics=discovery_diagnostics,
                        pages=[{'url': p['url'], 'requested_url': p['requested_url'], 'status': p['status'],
                                'title': p.get('title', ''), 'checksum': compute_payload_checksum(p)} for p in documents],
                        skipped_candidates=skipped)
        if on_decision is not None:
            on_decision(decision)
        decisions.append(decision)
        save_json(root / 'progress.json', {'completed': len(decisions), 'total': len(scope), 'last_name': target['canonical_name'],
                                         'decisions': dict(Counter(d['decision'] for d in decisions))})
        progress(f'{len(decisions)}/{len(scope)} {decision["decision"]}: {target["canonical_name"]}', flush=True)
    decisions_by_id = {d['destination_id']: d for d in decisions}
    reviews = [decisions_by_id.get(identifier, {'destination_id': identifier, 'name': row['name'],
                'description': None, 'decision': 'PRESERVE_PREVIOUS_REVIEW'}) for identifier, row in prior.items()]
    save_json(root / 'decisions.json', decisions)
    save_json(root / 'reviews.json', reviews)
    reasons = [{**{k: d[k] for k in ['destination_id', 'name', 'decision', 'description', 'primary_reason',
                'reason_label', 'reason_codes', 'identity_basis', 'diagnostics', 'evidence_summary', 'discovery_diagnostics']},
                'source_urls': [s['url'] for s in d['sources']],
                'page_status_counts': dict(Counter(p['status'] for p in d['pages'])),
                'skipped_candidate_counts': dict(Counter(p['status'] for p in d['skipped_candidates']))} for d in decisions]
    save_json(root / 'reasons.json', reasons)
    files = {p.relative_to(root).as_posix(): compute_payload_checksum(json.loads(p.read_text()))
             for p in sorted(root.rglob('*.json')) if p.name not in {'manifest.json', 'progress.json'}}
    manifest = {**binding, 'created_at': datetime.now(timezone.utc).isoformat(), 'files': files,
                'binary_files': {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((root / 'pdfs').glob('*.pdf'))},
                'research_count': len(scope), 'previously_held': sum(prior[r['destination_id']].get('decision') == 'IDENTITY_OR_OPERATION_REVIEW' for r in scope),
                'descriptions_updated': sum(d['description'] is not None for d in decisions),
                'decision_counts': dict(Counter(d['decision'] for d in decisions)),
                'primary_reason_counts': dict(Counter(d['primary_reason'] for d in decisions)),
                'page_status_counts': dict(Counter(p['status'] for d in decisions for p in d['pages'])),
                'new_search_candidates': 0 if provider == 'direct' else sum(d['candidates_discovered'] for d in decisions)}
    if provider == 'direct':
        manifest['direct_candidates_discovered'] = sum(d['candidates_discovered'] for d in decisions)
        queries = [json.loads(p.read_text())['value'] for p in (root / 'site-searches').glob('*.json')]
        manifest.update(site_query_records=len(queries), site_query_status_counts=dict(Counter(q['status'] for q in queries)),
                        site_query_candidates=sum(len(q.get('candidates', [])) for q in queries))
    save_json(root / 'manifest.json', manifest)
    return manifest
