"""Batch Traditional Chinese translator using Gemini REST API with mode toggle and 7-day cache."""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import requests

from config import (
    DEFAULT_GEMINI_MODEL,
    GEMINI_API_BASE,
    SUMMARY_MAX_CHARS,
    TRANSLATION_BATCH_SIZE,
    TRANSLATION_CACHE_DAYS,
    TRANSLATION_CACHE_PATH,
    TZ_UTC8,
    is_card_translation_enabled,
    now_utc8,
)
from processor import normalize_url

logger = logging.getLogger(__name__)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def detect_title_language(title: str, zh_ratio_threshold: float = 0.20) -> str:
    """Detect whether a title is already Traditional Chinese ('zh') or foreign ('en'/'ja'/'ko'/'other')."""
    text = (title or "").strip()
    if not text:
        return "other"

    if len(_KANA_RE.findall(text)) >= 2:
        return "ja"
    if len(_HANGUL_RE.findall(text)) >= 2:
        return "ko"

    cjk_count = len(_CJK_RE.findall(text))
    non_space = re.sub(r"\s+", "", text)
    ratio = cjk_count / max(1, len(non_space))

    if ratio >= zh_ratio_threshold or cjk_count >= 4:
        return "zh"
    if _LATIN_RE.search(text):
        return "en"
    return "other"


def truncate_summary(summary: str, max_chars: int = SUMMARY_MAX_CHARS) -> str:
    """Truncate summary cleanly to max_chars (200 chars)."""
    text = re.sub(r"\s+", " ", (summary or "").strip())
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


def load_and_prune_cache(
    cache_path: Path = TRANSLATION_CACHE_PATH,
    reference_now: datetime.datetime | None = None,
    max_days: int = TRANSLATION_CACHE_DAYS,
) -> dict[str, dict[str, Any]]:
    """Load 7-day translation cache keyed by normalized URL and prune expired entries."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    cutoff = ref - datetime.timedelta(days=max_days)

    if not cache_path.exists():
        return {}

    try:
        raw_data = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(raw_data, dict):
            return {}
    except (OSError, ValueError) as exc:
        logger.warning("Failed to read translation cache %s: %s", cache_path, exc)
        return {}

    pruned: dict[str, dict[str, Any]] = {}
    for key, entry in raw_data.items():
        if not isinstance(entry, dict) or not entry.get("title_zh"):
            continue
        cached_at_str = entry.get("cached_at", "")
        try:
            cached_dt = datetime.datetime.fromisoformat(cached_at_str.replace("Z", "+00:00"))
            if cached_dt.tzinfo is None:
                cached_dt = cached_dt.replace(tzinfo=TZ_UTC8)
            cached_dt = cached_dt.astimezone(TZ_UTC8)
        except (TypeError, ValueError, AttributeError):
            continue
        if cached_dt >= cutoff:
            pruned[key] = entry

    return pruned


def save_cache(
    cache: dict[str, dict[str, Any]],
    cache_path: Path = TRANSLATION_CACHE_PATH,
) -> None:
    """Persist translation cache as formatted UTF-8 JSON."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _strip_json_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _call_gemini_batch(
    batch_payload: list[dict[str, Any]],
    api_key: str,
    model: str,
    session: requests.Session | None = None,
) -> dict[int, dict[str, str]]:
    """Call Gemini REST API v1beta for a batch of 15-20 articles."""
    endpoint = f"{GEMINI_API_BASE}/{model}:generateContent"
    prompt = (
        "你是台灣資安、個資與 AI 科技新聞專業編譯。\n"
        "請將以下 JSON 陣列中每一筆的 title 與 summary 翻譯成「台灣慣用的正體中文」（繁體中文）。\n"
        "翻譯規則：\n"
        "1. 使用台灣科技與資安慣用語（例如：資安、個資、資料外洩、漏洞、勒索軟體、修補、伺服器、模型、程式碼）。\n"
        "2. 保留常見英文專有名詞、公司與技術縮寫（例如：CVE、AI、LLM、API、Zero-day、GPT、Claude、Gemini、OpenAI、DeepMind、CISA、DDoS、XSS、RCE）。\n"
        "3. 若 summary 為空字串，回傳空字串即可。\n"
        "4. 嚴格回傳 JSON 陣列，每筆包含 id (整數)、title_zh (字串)、summary_zh (字串)，不得包含其他說明文字。\n\n"
        f"輸入資料：\n{json.dumps(batch_payload, ensure_ascii=False)}"
    )

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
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
        raise ValueError("Gemini response missing candidates")

    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    raw_text = "".join(str(p.get("text") or "") for p in parts)
    parsed = json.loads(_strip_json_fences(raw_text))

    if isinstance(parsed, dict) and "items" in parsed:
        parsed = parsed["items"]
    if not isinstance(parsed, list):
        raise ValueError("Gemini translation output is not a JSON list")

    mapping: dict[int, dict[str, str]] = {}
    for row in parsed:
        if not isinstance(row, dict) or "id" not in row:
            continue
        try:
            row_id = int(row["id"])
        except (TypeError, ValueError):
            continue
        title_zh = str(row.get("title_zh") or "").strip()
        summary_zh = str(row.get("summary_zh") or "").strip()
        if title_zh:
            mapping[row_id] = {"title_zh": title_zh, "summary_zh": summary_zh}
    return mapping


def translate_articles(
    articles: list[dict[str, Any]],
    enable_translation: bool | None = None,
    api_key: str | None = None,
    model: str | None = None,
    cache_path: Path = TRANSLATION_CACHE_PATH,
    batch_size: int = TRANSLATION_BATCH_SIZE,
    session: requests.Session | None = None,
    reference_now: datetime.datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Stage 4: Optional batch translation controlled by ENABLE_CARD_TRANSLATION (default False).

    - When enable_translation is False: skips per-article API calls, keeps original text.
    - When enable_translation is True: skips Chinese titles, hits 7-day URL cache, and
      batch-translates uncached foreign articles via Gemini REST API with graceful degradation.
    """
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    card_translation_enabled = (
        enable_translation if enable_translation is not None else is_card_translation_enabled()
    )
    resolved_key = (
        api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
    ).strip()
    resolved_model = (
        model if model is not None else os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    ).strip() or DEFAULT_GEMINI_MODEL

    cache = load_and_prune_cache(cache_path=cache_path, reference_now=ref)

    stats: dict[str, Any] = {
        "enabled": bool(card_translation_enabled),
        "model": resolved_model,
        "skipped_zh": 0,
        "skipped_disabled": 0,
        "cache_hits": 0,
        "api_translated": 0,
        "fallback_original": 0,
        "api_batches_called": 0,
        "api_batches_failed": 0,
        "api_key_configured": bool(resolved_key),
    }

    results: list[dict[str, Any]] = []
    to_translate_indices: list[int] = []

    for article in articles:
        item = dict(article)
        title_orig = (item.get("title_orig") or "").strip()
        summary_short = truncate_summary(item.get("summary_orig") or "", SUMMARY_MAX_CHARS)
        item["summary_orig"] = summary_short

        norm_url = item.get("normalized_url") or normalize_url(item.get("url", ""))
        item["normalized_url"] = norm_url

        lang = detect_title_language(title_orig)
        item["original_lang"] = lang

        # Quota-saving mode (ENABLE_CARD_TRANSLATION=false): never call card translation API
        if not card_translation_enabled:
            item["title_zh"] = title_orig
            item["summary_zh"] = summary_short
            item["is_translated"] = False
            if lang == "zh":
                stats["skipped_zh"] += 1
            else:
                stats["skipped_disabled"] += 1
            results.append(item)
            continue

        if lang == "zh":
            item["title_zh"] = title_orig
            item["summary_zh"] = summary_short
            item["is_translated"] = False
            stats["skipped_zh"] += 1
            results.append(item)
            continue

        cached = cache.get(norm_url)
        if cached and cached.get("title_zh"):
            item["title_zh"] = cached["title_zh"]
            item["summary_zh"] = truncate_summary(
                cached.get("summary_zh", summary_short), SUMMARY_MAX_CHARS
            )
            item["is_translated"] = True
            stats["cache_hits"] += 1
            results.append(item)
            continue

        item["title_zh"] = title_orig
        item["summary_zh"] = summary_short
        item["is_translated"] = False
        to_translate_indices.append(len(results))
        results.append(item)

    if not card_translation_enabled:
        save_cache(cache, cache_path)
        return results, stats

    if not to_translate_indices:
        save_cache(cache, cache_path)
        return results, stats

    if not resolved_key:
        logger.warning(
            "GEMINI_API_KEY is not set; keeping original text for %d foreign articles.",
            len(to_translate_indices),
        )
        stats["fallback_original"] += len(to_translate_indices)
        save_cache(cache, cache_path)
        return results, stats

    effective_batch_size = max(1, min(20, int(batch_size)))
    for start in range(0, len(to_translate_indices), effective_batch_size):
        chunk_indices = to_translate_indices[start : start + effective_batch_size]
        payload = [
            {
                "id": local_id,
                "title": results[art_idx]["title_orig"],
                "summary": results[art_idx]["summary_orig"],
            }
            for local_id, art_idx in enumerate(chunk_indices)
        ]

        stats["api_batches_called"] += 1
        try:
            translated_map = _call_gemini_batch(
                batch_payload=payload,
                api_key=resolved_key,
                model=resolved_model,
                session=session,
            )
        except Exception as exc:  # noqa: BLE001 — graceful degradation per batch
            logger.error(
                "Gemini batch translation failed (batch %d): %s",
                stats["api_batches_called"],
                exc,
            )
            stats["api_batches_failed"] += 1
            stats["fallback_original"] += len(chunk_indices)
            continue

        for local_id, art_idx in enumerate(chunk_indices):
            trans = translated_map.get(local_id)
            if trans and trans.get("title_zh"):
                results[art_idx]["title_zh"] = trans["title_zh"]
                results[art_idx]["summary_zh"] = truncate_summary(
                    trans.get("summary_zh", results[art_idx]["summary_orig"]),
                    SUMMARY_MAX_CHARS,
                )
                results[art_idx]["is_translated"] = True
                stats["api_translated"] += 1

                norm_url = results[art_idx]["normalized_url"]
                if norm_url:
                    cache[norm_url] = {
                        "title_zh": results[art_idx]["title_zh"],
                        "summary_zh": results[art_idx]["summary_zh"],
                        "original_lang": results[art_idx]["original_lang"],
                        "cached_at": ref.isoformat(),
                    }
            else:
                stats["fallback_original"] += 1

    save_cache(cache, cache_path)
    return results, stats
