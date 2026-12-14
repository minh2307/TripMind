"""OSM extraction must fail closed before the existing Bronze writer runs."""

from datetime import datetime, timezone
from contextlib import nullcontext

import httpx
import pytest

from pipelines.tripmind_de import osm_connector as osm


def payload():
    return {
        "elements": [
            {
                "type": "node",
                "id": 123,
                "lat": 16.06,
                "lon": 108.22,
                "timestamp": "2026-12-10T09:00:00Z",
                "tags": {"name": "Cầu Rồng", "tourism": "attraction"},
            },
            {
                "type": "way",
                "id": 123,
                "center": {"lat": 16.07, "lon": 108.23},
                "timestamp": "2026-12-10T10:00:00Z",
                "tags": {"name": "Bảo tàng"},
            },
        ]
    }


def test_query_validates_bbox_and_uses_metadata_and_watermark():
    query = osm.build_overpass_query((16.0, 108.1, 16.1, 108.3), datetime(2026, 12, 10, tzinfo=timezone.utc))
    assert '(newer:"2026-12-10T00:00:00Z")' in query
    assert "out meta center;" in query
    for bbox in [(17, 108, 16, 109), (0, 0, 1, 1), (8, 102, 23, 110), (16, float("nan"), 17, 109)]:
        with pytest.raises(ValueError):
            osm.build_overpass_query(bbox)


def test_parse_preserves_osm_metadata_and_distinguishes_element_types():
    records = osm.parse_overpass_response(payload(), "48")
    assert [r["source_record_id"] for r in records] == ["node/123", "way/123"]
    assert records[1]["latitude"] == 16.07
    assert records[1]["longitude"] == 108.23
    assert records[0]["source_updated_at"] == "2026-12-10T09:00:00Z"
    assert records[0]["raw_payload"] == payload()["elements"][0]


def test_english_name_is_retained_when_local_name_is_blank():
    data = payload()
    data["elements"][0]["tags"] = {"name": "  ", "name:en": "Ganesa"}
    record = osm.parse_overpass_response(data, "48")[0]
    assert record["raw_name"] == "Ganesa"
    assert record["raw_payload"] == data["elements"][0]


@pytest.mark.parametrize(
    "response",
    [
        {"remark": "runtime error: Query timed out", **payload()},
        {"elements": "broken"},
        {"elements": [{"type": "node", "id": 1, "lat": 16, "lon": 108}]},
    ],
)
def test_partial_or_malformed_response_is_rejected(response):
    with pytest.raises(ValueError):
        osm.parse_overpass_response(response, "48")


def test_retries_transient_errors_but_rejects_partial_success():
    requests = []
    sleeps = []

    def respond(request):
        requests.append(request)
        return httpx.Response(429 if len(requests) == 1 else 200, json=payload())

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        connector = osm.OSMConnector(client=client, sleep=sleeps.append)
        records = connector.fetch((16, 108, 16.1, 108.3), "48", rate_limit_rpm=30)
    assert len(requests) == 2
    assert sleeps and sleeps[0] >= 1
    assert len(records) == 2


def test_watermark_scope_is_stable_and_changes_with_bbox():
    scope = osm.watermark_scope("48", (16, 108, 16.1, 108.3))
    assert scope == osm.watermark_scope("48", (16.0, 108.0, 16.1, 108.3))
    assert scope != osm.watermark_scope("48", (16, 108, 16.2, 108.3))
    assert len(scope) <= 20


def test_unapproved_source_never_calls_network(monkeypatch):
    from pipelines.tripmind_de.contracts import LicenseGateError

    def deny(*args):
        raise LicenseGateError("not approved")

    monkeypatch.setattr(osm, "enforce_tos_gate", deny)
    with pytest.raises(LicenseGateError):
        osm.ingest_osm(None, None, (16, 108, 16.1, 108.3), "48")


def test_failed_fetch_never_calls_bronze_writer(monkeypatch):
    monkeypatch.setattr(osm, "enforce_tos_gate", lambda *args: {"id": "source", "rate_limit_rpm": 30})
    monkeypatch.setattr(osm, "get_watermark", lambda *args: None)
    monkeypatch.setattr(osm, "validate_province", lambda *args: None)
    monkeypatch.setattr(osm, "source_lock", lambda *args: nullcontext())
    monkeypatch.setattr(osm, "record_request", lambda *args: nullcontext())
    writes = []
    monkeypatch.setattr(osm, "ingest_bronze_batch", lambda **kwargs: writes.append(kwargs))
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"remark": "timeout", **payload()}))
    ) as client:
        with pytest.raises(ValueError):
            osm.ingest_osm(None, None, (16, 108, 16.1, 108.3), "48", connector=osm.OSMConnector(client=client))
    assert writes == []


def test_retry_after_is_respected():
    sleeps = []
    attempts = []

    def respond(request):
        attempts.append(request)
        return (
            httpx.Response(429, headers={"Retry-After": "120"})
            if len(attempts) == 1
            else httpx.Response(200, json=payload())
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        osm.OSMConnector(client=client, sleep=sleeps.append).fetch((16, 108, 16.1, 108.3), "48")
    assert sleeps[0] >= 120


def test_unknown_province_is_rejected_before_network():
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, *args):
            pass

        def fetchone(self):
            return None

    class DB:
        def cursor(self):
            return Cursor()

    with pytest.raises(ValueError, match="province"):
        osm.validate_province(DB(), "99")
