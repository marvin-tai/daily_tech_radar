"""Unified Gemini REST client with structured responseSchema, 503/429 retry, and endpoint fallback."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

import requests

from config import GEMINI_API_BASE

logger = logging.getLogger(__name__)

VERTEX_EXPRESS_API_BASE = "https://aiplatform.googleapis.com/v1/publishers/google/models"

# Per-process cache remembering which base URL succeeded for a given run
_RESOLVED_API_BASE: str | None = None


def reset_resolved_base() -> None:
    """Reset cached endpoint selection (used in unit tests)."""
    global _RESOLVED_API_BASE
    _RESOLVED_API_BASE = None


def strip_json_fences(text: str) -> str:
    """Strip optional Markdown ```json code fences from model output."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _extract_error_detail(resp: Any) -> str:
    """Extract sanitized Google API error status/reason/message without leaking credentials."""
    status_code = getattr(resp, "status_code", "unknown")
    try:
        err_json = resp.json()
        if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
            err = err_json["error"]
            g_status = err.get("status") or ""
            g_msg = err.get("message") or ""
            reason = ""
            for detail in err.get("details") or []:
                if isinstance(detail, dict) and detail.get("reason"):
                    reason = str(detail["reason"])
                    break
            parts = [p for p in (f"HTTP {status_code}", g_status, reason, g_msg) if p]
            return " | ".join(parts)[:300]
    except Exception:  # noqa: BLE001
        pass
    raw_text = str(getattr(resp, "text", "") or "").strip().replace("\n", " ")
    return f"HTTP {status_code} | {raw_text[:200]}" if raw_text else f"HTTP {status_code}"


def _candidate_bases() -> list[str]:
    """Return ordered list of API base URLs to try (custom override, cached, or Studio -> Vertex Express)."""
    custom_base = os.environ.get("GEMINI_API_BASE", "").strip().rstrip("/")
    if custom_base:
        return [custom_base]
    if _RESOLVED_API_BASE:
        return [_RESOLVED_API_BASE]
    return [GEMINI_API_BASE.rstrip("/"), VERTEX_EXPRESS_API_BASE]


def call_gemini_json(
    prompt: str,
    api_key: str,
    model: str,
    temperature: float = 0.2,
    response_schema: dict[str, Any] | None = None,
    session: requests.Session | None = None,
    timeout: int = 60,
    max_retries: int = 2,
) -> Any:
    """Call Gemini generateContent expecting JSON output, with schema enforcement and transient retry."""
    global _RESOLVED_API_BASE

    gen_config: dict[str, Any] = {
        "temperature": temperature,
        "responseMimeType": "application/json",
    }
    if response_schema:
        gen_config["responseSchema"] = response_schema

    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_config,
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    requester = session or requests
    bases = _candidate_bases()
    errors: list[str] = []

    for idx, base_url in enumerate(bases):
        endpoint = f"{base_url}/{model}:generateContent"
        resp = None
        for attempt in range(max_retries + 1):
            resp = requester.post(endpoint, headers=headers, json=body, timeout=timeout)
            if resp.status_code == 200:
                if not os.environ.get("GEMINI_API_BASE", "").strip():
                    _RESOLVED_API_BASE = base_url
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    raise ValueError("Gemini response missing candidates")
                parts = ((candidates[0].get("content") or {}).get("parts")) or []
                raw_text = "".join(str(p.get("text") or "") for p in parts)
                return json.loads(strip_json_fences(raw_text))

            if resp.status_code in (429, 503) and attempt < max_retries:
                backoff = 2 * (attempt + 1)
                logger.warning(
                    "Gemini returned HTTP %s (attempt %d/%d); retrying in %ds...",
                    resp.status_code,
                    attempt + 1,
                    max_retries + 1,
                    backoff,
                )
                time.sleep(backoff)
                continue
            break

        detail = _extract_error_detail(resp)
        errors.append(f"{base_url}: {detail}")

        # Only retry alternate surface on auth/permission mismatch (401/403)
        if resp is not None and resp.status_code in (401, 403) and idx + 1 < len(bases):
            logger.info(
                "Gemini endpoint %s returned HTTP %s; retrying fallback endpoint %s",
                base_url,
                resp.status_code,
                bases[idx + 1],
            )
            continue
        break

    raise RuntimeError("; ".join(errors))
