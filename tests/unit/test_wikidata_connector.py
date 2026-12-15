"""Wikidata extraction preserves CC0 structured revision metadata and bounded requests."""

import httpx
import pytest
from pipelines.tripmind_de import wikidata_connector as wiki


def entity(qid="Q1"):
    return {
        "id": qid,
        "modified": "2026-12-10T00:00:00Z",
        "lastrevid": 1,
        "labels": {"vi": {"value": "Địa điểm"}},
        "descriptions": {"vi": {"value": "di sản"}},
        "claims": {"P625": [{"mainsnak": {"datavalue": {"value": {"latitude": 16.06, "longitude": 108.22}}}}]},
    }


def test_request_limits_chunking_user_agent_and_snapshot():
    requests = []
    sleeps = []

    def respond(request):
        requests.append(request)
        ids = request.url.params["ids"].split("|")
        assert len(ids) <= 50
        return httpx.Response(200, json={"entities": {x: entity(x) for x in ids}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        connector = wiki.WikidataConnector(
            client=client, user_agent="TripMind/1.0 (mailto:ops@example.org)", sleep=sleeps.append
        )
        records = connector.fetch([f"Q{x}" for x in range(1, 102)], "48", rate_limit_rpm=999)
    assert len(records) == 101 and len(requests) == 3
    assert sleeps and min(sleeps) >= 0
    assert all("mailto:" in r.headers["User-Agent"] for r in requests)
    assert records[0]["raw_payload"]["license"] == "CC0-1.0"
    assert records[0]["raw_payload"]["snapshot_at"]
    assert records[0]["raw_name"] == "Địa điểm"


def test_malformed_and_missing_coordinates_fail_closed():
    data = entity()
    data["claims"] = {}
    with pytest.raises(ValueError, match="coordinates"):
        wiki.parse_entity(data, "48", "2026-12-12T00:00:00Z")


def test_contact_required_before_network():
    with pytest.raises(ValueError, match="contact"):
        wiki.WikidataConnector(user_agent="TripMind/1.0")


@pytest.mark.parametrize("contact", ["https://example.com/your-contact", "<your-email-or-public-project-url>"])
def test_placeholder_user_agent_is_not_a_configured_contact(monkeypatch, contact):
    monkeypatch.setenv("WIKIDATA_USER_AGENT", f"TripMindAI/0.1.0 ({contact})")
    with pytest.raises(ValueError, match="contact"):
        wiki.WikidataConnector()


def test_retry_is_bounded_and_respects_retry_after():
    requests = []
    sleeps = []

    def respond(request):
        requests.append(request)
        return httpx.Response(429, headers={"Retry-After": "3"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        connector = wiki.WikidataConnector(
            client=client, user_agent="TripMind/1.0 (mailto:ops@example.org)", sleep=sleeps.append
        )
        with pytest.raises(httpx.HTTPStatusError):
            connector.fetch(["Q1"], "48")
    assert len(requests) == 3 and min(sleeps) >= 3


def test_http_200_maxlag_obeys_retry_after_without_accepting_partial_data():
    requests, sleeps = [], []
    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(200, headers={"Retry-After": "5"}, json={"error": {"code": "maxlag"}})
        return httpx.Response(200, json={"entities": {"Q1": entity()}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        connector = wiki.WikidataConnector(client=client, user_agent="TripMind/1.0 (mailto:ops@example.org)", sleep=sleeps.append)
        records = connector.fetch(["Q1"], "48")
    assert len(requests) == 2 and min(sleeps) >= 5
    assert len(records) == 1 and records[0]["source_record_id"] == "Q1"


def test_registry_gate_precedes_any_network_request(monkeypatch):
    from pipelines.tripmind_de.contracts import LicenseGateError

    def denied(*args):
        raise LicenseGateError("unapproved")

    monkeypatch.setattr(wiki, "enforce_tos_gate", denied)

    class Connector:
        def fetch(self, *args, **kwargs):
            pytest.fail("unapproved source made network request")

    with pytest.raises(LicenseGateError):
        wiki.ingest_wikidata(None, None, ["Q1"], "48", connector=Connector())


def test_entity_evidence_can_retain_non_place_records_without_ingesting_them():
    data = entity()
    data['claims'] = {'P31':[{'mainsnak':{'datavalue':{'value':{'id':'Q5'}}}}]}
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'entities':{'Q1':data}}))) as client:
        connector=wiki.WikidataConnector(client=client,user_agent='TripMind/1.0 (mailto:ops@example.org)')
        assert connector.fetch_entities(['Q1']) == [data]
        with pytest.raises(ValueError,match='coordinates'):
            connector.fetch(['Q1'],'48')
