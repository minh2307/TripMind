"""LLM provider adapter for the grounded AI travel planner."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings


class ProviderUnavailableError(RuntimeError):
    """Raised when the configured LLM provider is unavailable, misconfigured, or timed out."""

    def __init__(self, message: str, *, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


@dataclass(frozen=True)
class PlannerProviderResult:
    """Normalized LLM planner output and genuine usage telemetry."""

    ordered_destination_ids: list[str]
    summary: str
    provider: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    estimated_cost_usd: float


def _estimate_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    return round((prompt_tokens * 0.15 + completion_tokens * 0.60) / 1_000_000.0, 6)


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Planner JSON payload must be an object.")
    return parsed


def _build_planner_messages(prompt_redacted: str, pois: list[dict[str, Any]], num_days: int, transport_mode: str) -> list[dict[str, str]]:
    poi_summary = [
        {
            "destination_id": p["destination_id"],
            "name": p.get("canonical_name"),
            "category": p.get("category"),
            "opening_hours": p.get("opening_hours_json"),
            "source": p.get("primary_source"),
        }
        for p in pois
    ]
    system = (
        "You are TripMind grounded travel planner. Select and order ONLY destination_id values from the provided "
        "Gold list. Return compact JSON: {\"ordered_destination_ids\": [...], \"summary\": \"...\"}."
    )
    user = json.dumps(
        {
            "prompt": prompt_redacted,
            "num_days": num_days,
            "transport_mode": transport_mode,
            "gold_pois": poi_summary,
        },
        ensure_ascii=False,
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def call_planner_provider(
    settings: Settings,
    prompt_redacted: str,
    pois: list[dict[str, Any]],
    num_days: int,
    transport_mode: str,
    timeout_seconds: float,
) -> PlannerProviderResult:
    """Call configured LLM provider with bounded timeout and return verified IDs + telemetry."""
    provider = settings.llm_provider.strip().lower()
    started = time.monotonic()

    if provider in {"mock", "deterministic"}:
        ids = [str(p["destination_id"]) for p in pois]
        prompt_tokens = max(1, len(prompt_redacted) // 4)
        completion_tokens = max(1, len(ids) * 16)
        elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
        return PlannerProviderResult(
            ordered_destination_ids=ids,
            summary=f"Lịch trình {num_days} ngày từ dữ liệu Gold đã xác minh.",
            provider=settings.llm_provider,
            model_name="grounded-planner-mock",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=elapsed_ms,
            estimated_cost_usd=0.0,
        )

    if timeout_seconds <= 0:
        raise ProviderUnavailableError("Planner deadline exceeded before provider call.", timed_out=True)

    api_key = settings.llm_api_key.strip()
    if not api_key:
        raise ProviderUnavailableError("LLM_API_KEY is not configured.", timed_out=False)

    messages = _build_planner_messages(prompt_redacted, pois, num_days, transport_mode)

    try:
        if provider in {"openai", "openai_compatible"}:
            resp = httpx.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": settings.llm_model,
                    "messages": messages,
                    "temperature": 0.2,
                },
                timeout=timeout_seconds,
            )
            if resp.status_code != 200:
                raise ProviderUnavailableError(f"Provider returned HTTP {resp.status_code}.", timed_out=False)
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = _parse_json_object(content)
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            completion_tokens = int(usage.get("completion_tokens") or 0)
        elif provider == "gemini":
            endpoint = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.llm_model}:generateContent"
            )
            resp = httpx.post(
                endpoint,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": json.dumps(messages, ensure_ascii=False)}]}],
                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
                },
                timeout=timeout_seconds,
            )
            if resp.status_code != 200:
                raise ProviderUnavailableError(f"Gemini returned HTTP {resp.status_code}.", timed_out=False)
            data = resp.json()
            content = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _parse_json_object(content)
            usage = data.get("usageMetadata") or {}
            prompt_tokens = int(usage.get("promptTokenCount") or 0)
            completion_tokens = int(usage.get("candidatesTokenCount") or 0)
        else:
            raise ProviderUnavailableError(f"Unsupported LLM provider: {settings.llm_provider}", timed_out=False)
    except ProviderUnavailableError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderUnavailableError("LLM provider request timed out.", timed_out=True) from exc
    except Exception as exc:
        raise ProviderUnavailableError(f"LLM provider error: {type(exc).__name__}", timed_out=False) from exc

    elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
    raw_ids = parsed.get("ordered_destination_ids")
    ordered_ids = [str(item) for item in raw_ids] if isinstance(raw_ids, list) else []
    summary = str(parsed.get("summary") or f"Lịch trình {num_days} ngày từ dữ liệu Gold đã xác minh.")
    return PlannerProviderResult(
        ordered_destination_ids=ordered_ids,
        summary=summary,
        provider=settings.llm_provider,
        model_name=settings.llm_model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=elapsed_ms,
        estimated_cost_usd=_estimate_cost_usd(prompt_tokens, completion_tokens),
    )
