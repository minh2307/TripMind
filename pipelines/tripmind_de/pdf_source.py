"""Extract bounded PDF text in a separate, resource-limited Python process."""
from __future__ import annotations

import io
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

MAX_PDF_BYTES = 2_000_000


def parse_pdf(data):
    if not data.startswith(b'%PDF-'):
        return {'status': 'PDF_INVALID'}
    if len(data) > MAX_PDF_BYTES:
        return {'status': 'PDF_SIZE_LIMIT'}
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], input=data,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12, check=False)
        if result.returncode or len(result.stdout) > 2_000_000:
            return {'status': 'PDF_RESOURCE_LIMIT'}
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {'status': 'PDF_RESOURCE_LIMIT'}
    except (OSError, ValueError):
        return {'status': 'PDF_INVALID'}


def _extract(data):
    from pypdf import PdfReader

    logging.getLogger('pypdf').setLevel(logging.CRITICAL)
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted:
        return {'status': 'PDF_ENCRYPTED'}
    if len(reader.pages) > 40:
        return {'status': 'PDF_PAGE_LIMIT'}
    title = str((reader.metadata or {}).get('/Title', ''))[:500]
    pages, total = [], 0
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ''
        total += len(text)
        if len(text) > 50_000 or total > 500_000:
            return {'status': 'PDF_TEXT_LIMIT'}
        lines = [re.sub(r'\s+', ' ', line).strip() for line in text.splitlines() if line.strip()]
        # Page boundaries and blank-line paragraphs preserve subject ownership.
        body = text
        heading = number == 1 and lines and lines[0] == title
        if heading:
            body = text.splitlines()[1:]
            body = '\n'.join(body)
        blocks = ([title] if heading else []) + [re.sub(r'\s+', ' ', block).strip() for block in re.split(r'\n\s*\n', body) if block.strip()]
        headings = [line for line in lines[:8] if len(line) <= 200]
        pages.append({'page_number': number, 'title': title if number == 1 else (headings[0] if headings else ''),
                      'headings': headings, 'blocks': blocks, 'status': 'OK' if text.strip() else 'PDF_NEEDS_OCR'})
    return {'status': 'OK' if any(p['blocks'] for p in pages) else 'PDF_NEEDS_OCR',
            'pdf_pages': pages, 'title': title, 'blocks': [], 'headings': [], 'entities': [], 'links': [], 'feeds': []}


if __name__ == '__main__':
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
        payload = sys.stdin.buffer.read(MAX_PDF_BYTES + 1)
        value = {'status': 'PDF_SIZE_LIMIT'} if len(payload) > MAX_PDF_BYTES else _extract(payload)
    except ImportError:
        value = {'status': 'PDF_READER_UNAVAILABLE'}
    except MemoryError:
        value = {'status': 'PDF_RESOURCE_LIMIT'}
    except Exception:
        value = {'status': 'PDF_INVALID'}
    print(json.dumps(value, ensure_ascii=False))
