"""PII redaction & Vietnamese text normalization helpers (Decree 13/2023/ND-CP)."""

from __future__ import annotations

import re
import unicodedata

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}(?!\d)")
API_KEY_RE = re.compile(r"\b(?:tm_live_|tm_test_|sk-|Bearer\s+)[A-Za-z0-9._-]{8,}\b")
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")

PII_FIELD_NAMES = frozenset(
    {"email", "user_email", "phone", "password", "password_hash", "api_key", "ip", "ip_raw", "token"}
)


def redact_pii_text(text: str | None) -> str | None:
    """Redact emails, phone numbers, API keys/tokens, and IPv4 addresses from free text."""
    if text is None:
        return None
    cleaned = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = API_KEY_RE.sub("[REDACTED_SECRET]", cleaned)
    cleaned = PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = IPV4_RE.sub("[REDACTED_IP]", cleaned)
    return cleaned


def strip_pii_keys(payload: dict) -> dict:
    """Return a copy of dict without PII keys and with redacted string values."""
    sanitized: dict = {}
    for key, value in payload.items():
        if key.lower() in PII_FIELD_NAMES:
            continue
        if isinstance(value, str):
            sanitized[key] = redact_pii_text(value)
        elif isinstance(value, dict):
            sanitized[key] = strip_pii_keys(value)
        else:
            sanitized[key] = value
    return sanitized


def normalize_vi_text(text: str) -> str:
    """Normalize Vietnamese string to unaccented lowercase ASCII for search & matching."""
    nfc = unicodedata.normalize("NFC", text).strip()
    replaced = nfc.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    without_marks = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())
