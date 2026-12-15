"""Real PDF bytes exercise the bounded reader and page-scoped evidence gates."""
import hashlib
import io

import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from pipelines.tripmind_de import destination_research as research


def pdf_bytes(texts, *, encrypted=False):
    writer = PdfWriter()
    writer.add_metadata({'/Title': 'My Khe Beach'})
    for text in texts:
        page = writer.add_blank_page(width=600, height=800)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject()
        lines = [line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') for line in text.splitlines()]
        stream.set_data(('BT /F1 12 Tf 20 740 Td ' + ' 0 -16 Td '.join('(' + line + ') Tj' for line in lines) + ' ET').encode())
        page[NameObject('/Contents')] = writer._add_object(stream)
    if encrypted:
        writer.encrypt('test-only-password')
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def target():
    return {'id': 'one', 'canonical_name': 'My Khe Beach', 'category': 'BEACH', 'locality': 'An Hai',
            'latitude': 16.0592, 'longitude': 108.2468, 'description': 'My Khe Beach tại An Hai, Đà Nẵng.'}


def test_actual_pdf_text_is_scoped_by_page_and_raw_bytes_are_checksummed(tmp_path):
    data = pdf_bytes(['My Khe Beach\nMy Khe Beach in An Hai has white sand.', 'Another beach\nAn Bang has coral reefs.'])
    def respond(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(200, content=data, headers={'content-type': 'application/pdf'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = research.Collector(tmp_path, client, resolve=lambda _: ['93.184.216.34'], sleep=lambda _: None)
        document = collector.fetch('https://baodanang.vn/beach.pdf')
    assert document['status'] == 'OK'
    assert len(document['pdf_pages']) == 2
    assert document['pdf_sha256'] == hashlib.sha256(data).hexdigest()
    assert (tmp_path / document['pdf_file']).read_bytes() == data
    result = research.evaluate(target(), {'raw_payload': {'tags': {}}}, {}, [document])
    assert result['description'] is None
    assert result['evidence_summary']['WHITE_SAND']['independent_votes'] == 1
    assert any(d.get('page_number') == 1 for d in result['diagnostics'])
    assert not any('CORAL' in d['supported_facts'] for d in result['diagnostics'])
    other = {'url': 'https://danangfantasticity.com/beach', 'status': 'OK', 'retrieved_at': document['retrieved_at'],
             'title': 'My Khe Beach', 'blocks': ['My Khe Beach tại An Hai sở hữu dải cát trắng mịn.']}
    accepted = research.evaluate(target(), {'raw_payload': {'tags': {}}}, {}, [document, other])
    assert accepted['description'].endswith('Bãi biển có bờ cát trắng.')
    assert accepted['sources'][0]['page_number'] == 1
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('PDF replay called HTTP'))) as client:
        assert research.Collector(tmp_path, client).fetch(document['requested_url']) == document
        (tmp_path / document['pdf_file']).write_bytes(b'tampered')
        with pytest.raises(ValueError, match='checksum'):
            research.Collector(tmp_path, client).fetch(document['requested_url'])


@pytest.mark.parametrize('data,status', [
    (b'not a PDF', 'PDF_INVALID'),
    (pdf_bytes(['']), 'PDF_NEEDS_OCR'),
    (pdf_bytes(['Secret'], encrypted=True), 'PDF_ENCRYPTED'),
    (pdf_bytes(['Page'] * 41), 'PDF_PAGE_LIMIT'),
], ids=['invalid', 'scan', 'encrypted', 'page-limit'])
def test_unusable_pdf_has_a_specific_reason_instead_of_evidence(data, status):
    assert research.parse_pdf(data)['status'] == status


def test_pdf_page_cannot_borrow_identity_or_locality_from_another_page():
    pages = [{'page_number': 1, 'title': 'My Khe Beach', 'headings': ['My Khe Beach'], 'blocks': ['My Khe Beach in An Hai.']},
             {'page_number': 2, 'title': 'Other places', 'headings': ['Other places'], 'blocks': ['My Khe Beach has white sand.']}]
    doc = {'url': 'https://baodanang.vn/brochure.pdf', 'status': 'OK', 'retrieved_at': '2026-12-15T00:00:00Z',
           'pdf_pages': pages, 'pdf_sha256': 'raw-pdf-checksum', 'title': 'My Khe Beach', 'blocks': []}
    result = research.evaluate(target(), {'raw_payload': {'tags': {}}}, {}, [doc])
    assert result['description'] is None
    assert not result['evidence_summary']
    assert len(result['diagnostics']) == 2


def test_sealed_pdf_manifest_detects_binary_tampering(tmp_path):
    from pipelines.tripmind_de.province_crawl import save_json
    from pipelines.tripmind_de.text_utils import compute_payload_checksum
    previous = {'count': 1}
    raw = tmp_path / 'pdfs/source.pdf'
    raw.parent.mkdir()
    raw.write_bytes(pdf_bytes(['My Khe Beach']))
    manifest = {'policy_version': research.POLICY_VERSION, 'previous_manifest_checksum': compute_payload_checksum(previous),
                'files': {}, 'binary_files': {'pdfs/source.pdf': hashlib.sha256(raw.read_bytes()).hexdigest()}}
    save_json(tmp_path / 'manifest.json', manifest)
    research.load_research(tmp_path, previous)
    raw.write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum'):
        research.load_research(tmp_path, previous)


def test_pdf_worker_timeout_is_not_a_verified_document(monkeypatch):
    import subprocess
    from pipelines.tripmind_de import pdf_source
    def timeout(*a, **kw):
        raise subprocess.TimeoutExpired('pdf-worker', 12)
    monkeypatch.setattr(pdf_source.subprocess, 'run', timeout)
    assert pdf_source.parse_pdf(pdf_bytes(['My Khe Beach']))['status'] == 'PDF_RESOURCE_LIMIT'
