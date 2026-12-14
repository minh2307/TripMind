"""PII redaction & Vietnamese text normalization helpers (Decree 13/2023/ND-CP)."""

from __future__ import annotations

import re
import unicodedata
from ipaddress import IPv6Address

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}(?!\d)")
API_KEY_RE = re.compile(r"\b(?:tm_live_|tm_test_|sk-|(?i:Bearer)\s+)[A-Za-z0-9._-]{8,}\b")
JWT_RE = re.compile(r"(?<![\w-])eyJ[\w-]*\.eyJ[\w-]*\.[\w-]+(?![\w-])", re.ASCII)
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
IPV6_CANDIDATE_RE = re.compile(r"(?<![\w:.])[0-9a-f:.]+(?:%[\w.-]+)?(?![\w:.])", re.IGNORECASE)

PII_FIELD_NAMES = frozenset(
    {
        "email", "user_email", "phone", "password", "password_hash", "api_key", "ip", "ip_raw", "token",
        "access_token", "refresh_token", "id_token", "authorization",
    }
)


def redact_pii_text(text: str | None) -> str | None:
    """Redact emails, phone numbers, credentials, and IP addresses from free text."""
    if text is None:
        return None
    cleaned = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = API_KEY_RE.sub("[REDACTED_SECRET]", cleaned)
    cleaned = JWT_RE.sub("[REDACTED_SECRET]", cleaned)
    cleaned = IPV6_CANDIDATE_RE.sub(_redact_ipv6, cleaned)
    cleaned = PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = IPV4_RE.sub("[REDACTED_IP]", cleaned)
    return cleaned


def _redact_ipv6(match: re.Match[str]) -> str:
    candidate = match.group()
    address = candidate.rstrip(".")
    if address.count(":") < 2:
        return candidate
    try:
        IPv6Address(address)
    except ValueError:
        return candidate
    return "[REDACTED_IP]" + candidate[len(address):]


def strip_pii_keys(payload: dict) -> dict:
    """Remove PII keys and redact text across nested mappings and arrays."""
    sanitized: dict = {}
    for key, value in payload.items():
        if key.lower() in PII_FIELD_NAMES or redact_pii_text(key) != key:
            continue
        sanitized[key] = _redact_value(value)
    return sanitized


def _redact_value(value: object) -> object:
    if isinstance(value, str):
        return redact_pii_text(value)
    if isinstance(value, dict):
        return strip_pii_keys(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


def normalize_vi_text(text: str) -> str:
    """Normalize Vietnamese string to unaccented lowercase ASCII for search & matching."""
    nfc = unicodedata.normalize("NFC", text).strip()
    replaced = nfc.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    without_marks = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())
