"""Feedback PII protection at the FastAPI producer boundary."""

from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import Request

from app.core.pii import redact_pii_text, strip_pii_keys
from app.modules.destinations.router import FeedbackRequest, submit_destination_feedback


@pytest.mark.parametrize("field", ["Access_Token", "refresh_token", "id_token", "Authorization"])
def test_strips_nested_credential_fields(field: str) -> None:
    assert strip_pii_keys({"details": [{field: "opaque-fixture", "hours": "08:00-18:00"}]}) == {
        "details": [{"hours": "08:00-18:00"}]
    }


def test_redacts_bare_jwt_in_free_text() -> None:
    token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmaXh0dXJlIn0.fake_signature-fixture"
    assert redact_pii_text(f"Login token ({token}).") == "Login token ([REDACTED_SECRET])."
    assert redact_pii_text("Version 1.0.0 at docs.tripmind.example.") == "Version 1.0.0 at docs.tripmind.example."


@pytest.mark.parametrize("address", ["2001:db8::a3", "::ffff:192.0.2.91", "fe80::1%eth0", "::1"])
def test_redacts_ipv6_in_free_text(address: str) -> None:
    assert redact_pii_text(f"Peer [{address}] at 08:00-18:00, ratio 2:1.") == (
        "Peer [[REDACTED_IP]] at 08:00-18:00, ratio 2:1."
    )
    assert redact_pii_text(f"Peer {address}.") == "Peer [REDACTED_IP]."


def test_feedback_strips_nested_pii_before_publishing() -> None:
    published = []

    def publish(topic, payload, key):
        published.append((topic, payload, key))
        return True

    app = SimpleNamespace(state=SimpleNamespace(kafka=SimpleNamespace(publish=publish)))
    request = Request({"type": "http", "app": app})
    destination_id = UUID("0151c554-fa66-4e53-88b2-8635c34acd9a")

    payload = {
        "issue_type": "WRONG_HOURS",
        "note": "Contact reviewer@example.com",
        "suggested_fields": {
            "highlights": [
                {"eMaIl": "reviewer@example.com", "TOKEN": "opaque-secret", "hours": "07:00-18:00"},
                ["Call 0912345678", "Told via bearer testing_token123", "Origin 192.0.2.91", 7, False, None],
                {"reviewer@example.com": "private label", "text": "Contact reviewer@example.com"},
            ],
        },
    }

    response = submit_destination_feedback(destination_id, FeedbackRequest.model_validate(payload), request)
    assert response["status"] == "queued"
    [(topic, event, key)] = published
    assert topic == "poi_feedback_events"
    assert key == str(destination_id)
    assert event["note_redacted"] == "Contact [REDACTED_EMAIL]"
    assert event["suggested_fields"] == {
        "highlights": [
            {"hours": "07:00-18:00"},
            ["Call [REDACTED_PHONE]", "Told via [REDACTED_SECRET]", "Origin [REDACTED_IP]", 7, False, None],
            {"text": "Contact [REDACTED_EMAIL]"},
        ],
    }
