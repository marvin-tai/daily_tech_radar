"""Daily 3-category highlights generator using a single Gemini REST API call with graceful fallback."""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
from typing import Any

import requests

from config import (
    DEFAULT_GEMINI_MODEL,
    GEMINI_API_BASE,
    SUMMARY_MAX_CHARS,
    TZ_UTC8,
    now_utc8,
)
from translator import truncate_summary

logger = logging.getLogger(__name__)

NO_ACTIVITY_MESSAGE = "今日無重大相關動態"
TOPICS = ("privacy", "security", "ai")


def _strip_json_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _select_top_per_topic(
    articles: list[dict[str, Any]],
    top_n: int = 10,
) -> dict[str, list[dict[str, Any]]]:
    """Select top N ranked articles per topic (title + <=200-char summary only, never full body)."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for topic in TOPICS:
        matching = [a for a in articles if topic in (a.get("topics") or [])]
        matching.sort(
            key=lambda x: (float(x.get("hot_score", 0)), str(x.get("published_at", ""))),
            reverse=True,
        )
        grouped[topic] = matching[:top_n]
    return grouped


def _build_fallback_highlights(
    grouped: dict[str, list[dict[str, Any]]],
    model: str,
    ref_now: datetime.datetime,
    reason: str,
) -> dict[str, Any]:
    """Fallback to Top 3 article titles per topic when GEMINI_API_KEY is missing or API fails."""
    highlights: dict[str, Any] = {
        "mode": "fallback",
        "model": model,
        "generated_at": ref_now.isoformat(),
        "note": reason,
    }
    for topic in TOPICS:
        top_items = grouped.get(topic) or []
        if not top_items:
            highlights[topic] = [NO_ACTIVITY_MESSAGE]
        else:
            bullets: list[str] = []
            for art in top_items[:3]:
                title = (art.get("title_zh") or art.get("title_orig") or "").strip()
                source = (art.get("source_name") or "").strip()
                if title:
                    bullets.append(f"【{source}】{title}" if source else title)
            highlights[topic] = bullets or [NO_ACTIVITY_MESSAGE]
    return highlights


def _call_gemini_daily_summary(
    prompt_payload: dict[str, list[dict[str, str]]],
    api_key: str,
    model: str,
    session: requests.Session | None = None,
) -> dict[str, list[str]]:
    """Make exactly one Gemini REST API call to synthesize 3-5 Traditional Chinese bullets per topic."""
    endpoint = f"{GEMINI_API_BASE}/{model}:generateContent"
    prompt = (
        "你是台灣資安、個資保護與 AI 科技情報分析師。\n"
        "請根據下方三個分類（privacy 個資、security 資安、ai 人工智慧）當日熱度最高的文章標題與簡短摘要，"
        "以「台灣慣用的正體中文」（繁體中文）產出今日重點摘要。\n"
        "規則：\n"
        "1. 每個有文章的分類產出 3 至 5 點精簡條列重點（每點約 25～60 字），直接指出事件核心、受影響對象或趨勢。\n"
        "2. 保留常見英文專有名詞與技術縮寫（CVE、AI、LLM、API、Zero-day、CISA、OpenAI、DeepMind 等）。\n"
        f"3. 若某分類的輸入陣列為空，該分類必須只回傳 [\"{NO_ACTIVITY_MESSAGE}\"]。\n"
        "4. 嚴格回傳 JSON 物件，鍵名固定為 privacy、security、ai，值皆為字串陣列，不得包含額外說明。\n\n"
        f"輸入資料：\n{json.dumps(prompt_payload, ensure_ascii=False)}"
    )

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    requester = session or requests
    resp = requester.post(endpoint, headers=headers, json=body, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini summary response missing candidates")

    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    raw_text = "".join(str(p.get("text") or "") for p in parts)
    parsed = json.loads(_strip_json_fences(raw_text))
    if not isinstance(parsed, dict):
        raise ValueError("Gemini summary output is not a JSON object")

    result: dict[str, list[str]] = {}
    for topic in TOPICS:
        items = parsed.get(topic)
        if isinstance(items, list):
            cleaned = [str(x).strip() for x in items if str(x).strip()]
            result[topic] = cleaned[:5]
        else:
            result[topic] = []
    return result


def generate_daily_highlights(
    articles: list[dict[str, Any]],
    api_key: str | None = None,
    model: str | None = None,
    top_n: int = 10,
    session: requests.Session | None = None,
    reference_now: datetime.datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Generate daily_highlights across privacy, security, and ai with at most 1 Gemini API call."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    resolved_key = (
        api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
    ).strip()
    resolved_model = (
        model if model is not None else os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    ).strip() or DEFAULT_GEMINI_MODEL

    grouped = _select_top_per_topic(articles, top_n=top_n)
    stats: dict[str, Any] = {
        "model": resolved_model,
        "api_calls": 0,
        "mode": "fallback",
        "api_key_configured": bool(resolved_key),
        "error": "",
    }

    has_any_articles = any(bool(grouped[t]) for t in TOPICS)
    if not has_any_articles:
        highlights = _build_fallback_highlights(
            grouped, resolved_model, ref, reason="本期無符合條件之文章"
        )
        return highlights, stats

    if not resolved_key:
        logger.warning("GEMINI_API_KEY is not set; using Top-3 title fallback for daily_highlights.")
        highlights = _build_fallback_highlights(
            grouped,
            resolved_model,
            ref,
            reason="未設定 GEMINI_API_KEY，改顯示各分類熱度 Top 3 標題摘要",
        )
        return highlights, stats

    # Build compact payload containing ONLY title + short summary (<=200 chars)
    prompt_payload: dict[str, list[dict[str, str]]] = {}
    for topic in TOPICS:
        prompt_payload[topic] = [
            {
                "title": (a.get("title_zh") or a.get("title_orig") or "").strip(),
                "summary": truncate_summary(
                    a.get("summary_zh") or a.get("summary_orig") or "", SUMMARY_MAX_CHARS
                ),
                "source": (a.get("source_name") or "").strip(),
                "region": "台灣" if a.get("region") == "taiwan" else "國際",
            }
            for a in grouped[topic]
        ]

    stats["api_calls"] = 1
    try:
        ai_bullets = _call_gemini_daily_summary(
            prompt_payload=prompt_payload,
            api_key=resolved_key,
            model=resolved_model,
            session=session,
        )
    except Exception as exc:  # noqa: BLE001 — graceful degradation on summary failure
        logger.error("Gemini daily summary failed: %s", exc)
        stats["error"] = str(exc)
        highlights = _build_fallback_highlights(
            grouped,
            resolved_model,
            ref,
            reason="摘要 API 暫時異常，改顯示各分類熱度 Top 3 標題摘要",
        )
        return highlights, stats

    highlights: dict[str, Any] = {
        "mode": "gemini",
        "model": resolved_model,
        "generated_at": ref.isoformat(),
        "note": f"由 {resolved_model} 綜合當日熱度 Top {top_n} 文章自動彙整",
    }
    for topic in TOPICS:
        if not grouped[topic]:
            highlights[topic] = [NO_ACTIVITY_MESSAGE]
        elif ai_bullets.get(topic):
            highlights[topic] = ai_bullets[topic]
        else:
            # Per-topic fallback if model omitted one key
            highlights[topic] = _build_fallback_highlights(
                grouped, resolved_model, ref, reason=""
            )[topic]

    stats["mode"] = "gemini"
    return highlights, stats
