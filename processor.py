"""Topic classification, cross-source deduplication, time filtering, and normalized scoring."""

from __future__ import annotations

import csv
import datetime
import difflib
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from config import LOOKBACK_HOURS, TREND_HISTORY_PATH, TZ_UTC8, now_utc8

# Tracking query parameters stripped during URL normalization
TRACKING_PARAM_PREFIXES = ("utm_", "mtm_", "pk_", "hsa_")
TRACKING_PARAM_EXACT = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "yclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "ref",
        "ref_src",
        "ref_url",
        "source",
        "igshid",
        "oc",
        "spm",
        "from",
        "share",
        "si",
        "ved",
        "usg",
    }
)

# --- Bilingual Topic Keyword Rules (applied BEFORE translation) ---
# Chinese terms match as substrings; English terms/acronyms use ASCII word boundaries (\b)
# so short words like "AI", "LLM", "XSS", "CVE", "DDoS" never falsely match "mail", "said", "main",
# while still matching mixed Chinese+English headlines like "台灣AI資安".

TOPIC_ZH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "privacy": (
        "個資",
        "個人資料",
        "隱私",
        "隱私權",
        "資料外洩",
        "資料外流",
        "個資法",
        "個資保護",
        "個資外洩",
        "實名制",
        "數位足跡",
        "生物辨識",
        "人臉辨識",
        "個資委員會",
        "資料保護",
        "使用者資料",
        "用戶資料",
        "客戶資料外洩",
        "監控軟體",
        "非法蒐集",
        "去識別化",
    ),
    "security": (
        "資安",
        "資訊安全",
        "網路安全",
        "網安",
        "資通安全",
        "漏洞",
        "零日",
        "零時差",
        "勒索軟體",
        "勒索病毒",
        "駭客",
        "惡意程式",
        "惡意軟體",
        "木馬",
        "釣魚",
        "網路釣魚",
        "社交工程",
        "後門",
        "供應鏈攻擊",
        "滲透測試",
        "入侵",
        "阻斷服務",
        "防火牆",
        "零信任",
        "弱點",
        "資安修補",
        "安全更新",
        "憑證外洩",
        "密碼外洩",
        "竊密",
        "殭屍網路",
        "加密貨幣竊盜",
        "假網站",
        "詐騙連結",
        "資安院",
        "資安事件",
        "資安防護",
        "端點防護",
        "惡意套件",
    ),
    "ai": (
        "人工智慧",
        "人工智能",
        "生成式",
        "大型語言模型",
        "大語言模型",
        "語言模型",
        "機器學習",
        "深度學習",
        "神經網路",
        "多模態",
        "智慧代理",
        "代理程式",
        "算力",
        "模型微調",
        "推論模型",
        "文字轉圖片",
        "文字轉影片",
        "提示詞",
        "開源模型",
        "基礎模型",
        "模型訓練",
        "語音合成",
        "深偽",
        "換臉",
        "繪圖模型",
        "模型權重",
        "輝達晶片",
        "機器人模型",
    ),
}

# English keywords/acronyms compiled with re.ASCII | re.IGNORECASE + \b boundaries
TOPIC_EN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "privacy": (
        "privacy",
        "personal data",
        "data breach",
        "data leak",
        "data leaks",
        "data protection",
        "data broker",
        "surveillance",
        "biometric",
        "biometrics",
        "user data",
        "customer data",
        "exposed database",
        "credential leak",
        "leaked records",
        "identity theft",
        "wiretap",
        "anonymization",
        "PII",
        "GDPR",
        "CCPA",
        "PDPA",
        "HIPAA",
        "DPO",
        "E2EE",
        "FISA",
    ),
    "security": (
        "cybersecurity",
        "cyber security",
        "infosec",
        "information security",
        "vulnerability",
        "vulnerabilities",
        "ransomware",
        "malware",
        "phishing",
        "spyware",
        "trojan",
        "backdoor",
        "botnet",
        "exploit",
        "exploited",
        "zero-day",
        "zero day",
        "0-day",
        "0day",
        "hacker",
        "hackers",
        "hacking",
        "breach",
        "cyberattack",
        "cyber attack",
        "threat actor",
        "supply chain attack",
        "supply-chain attack",
        "zero trust",
        "patch tuesday",
        "security advisory",
        "security flaw",
        "security update",
        "remote code execution",
        "privilege escalation",
        "credential stuffing",
        "infostealer",
        "rootkit",
        "firewall",
        "endpoint security",
        "bug bounty",
        "CISA",
        "MITRE",
        "OWASP",
        "CVE",
        "XSS",
        "SQLi",
        "DDoS",
        "APT",
        "RCE",
        "SSRF",
        "CSRF",
        "MFA",
        "2FA",
        "SIEM",
        "EDR",
        "XDR",
        "WAF",
        "KEV",
        "CVSS",
    ),
    "ai": (
        "AI",
        "AIs",
        "LLM",
        "LLMs",
        "AGI",
        "GPT",
        "GPT-4",
        "GPT-4o",
        "GPT-5",
        "RAG",
        "LoRA",
        "RLHF",
        "NLP",
        "VLM",
        "SLM",
        "MCP",
        "artificial intelligence",
        "generative ai",
        "machine learning",
        "deep learning",
        "large language model",
        "language model",
        "foundation model",
        "neural network",
        "multimodal",
        "agentic",
        "ai agent",
        "ai agents",
        "ai model",
        "ai safety",
        "ai alignment",
        "ai chip",
        "ChatGPT",
        "OpenAI",
        "Anthropic",
        "Claude",
        "DeepMind",
        "Gemini",
        "Llama",
        "Mistral",
        "DeepSeek",
        "Qwen",
        "Copilot",
        "Midjourney",
        "Stable Diffusion",
        "Sora",
        "diffusion model",
        "fine-tuning",
        "fine tuning",
        "prompt injection",
        "jailbreak",
        "deepfake",
        "vibe coding",
        "model context protocol",
        "reasoning model",
        "open-weight",
        "open weights",
        "autonomous agent",
    ),
}

# Precompiled regex patterns using ASCII word boundaries (\b) for English terms
_TOPIC_EN_PATTERNS: dict[str, re.Pattern[str]] = {
    topic: re.compile(
        "|".join(rf"\b{re.escape(kw)}\b" for kw in keywords),
        flags=re.IGNORECASE | re.ASCII,
    )
    for topic, keywords in TOPIC_EN_KEYWORDS.items()
}

# Common trailing site names in RSS/Google News titles removed during similarity matching
_TITLE_SUFFIX_RE = re.compile(
    r"\s+[-–—|]\s+(?:iThome|中央社|CNA|Mobile01|Dcard|資安人|BleepingComputer|"
    r"The Hacker News|CISA|OpenAI|Google DeepMind|Yahoo新聞|聯合新聞網|自由時報).*$",
    flags=re.IGNORECASE,
)


def classify_topics(title: str, summary: str = "") -> list[str]:
    """Classify text into multi-label topics ['privacy', 'security', 'ai'] before translation."""
    text = f"{title or ''} {summary or ''}".strip()
    if not text:
        return []

    matched: list[str] = []
    for topic in ("privacy", "security", "ai"):
        zh_hit = any(kw in text for kw in TOPIC_ZH_KEYWORDS[topic])
        if zh_hit:
            matched.append(topic)
            continue
        if _TOPIC_EN_PATTERNS[topic].search(text):
            matched.append(topic)
    return matched


def normalize_url(url: str) -> str:
    """Normalize URL by stripping tracking query params, fragments, and redundant slashes."""
    if not url:
        return ""
    raw = url.strip()
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw

    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    elif netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]
    if netloc.startswith("www."):
        netloc = netloc[4:]

    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith(TRACKING_PARAM_PREFIXES)
        and k.lower() not in TRACKING_PARAM_EXACT
    ]
    filtered_params.sort(key=lambda pair: (pair[0], pair[1]))
    query = urlencode(filtered_params)

    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_title_for_dedup(title: str) -> str:
    """Normalize original title for cross-source duplicate matching."""
    cleaned = _TITLE_SUFFIX_RE.sub("", (title or "").strip())
    cleaned = cleaned.lower()
    cleaned = re.sub(r"[\s\-–—_|:：,，.。!！?？()（）\[\]【】\"'「」『』]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_iso_dt(iso_str: str, fallback: datetime.datetime) -> datetime.datetime:
    try:
        dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ_UTC8)
        return dt.astimezone(TZ_UTC8)
    except (TypeError, ValueError, AttributeError):
        return fallback


def filter_and_classify(
    raw_articles: list[dict[str, Any]],
    reference_now: datetime.datetime | None = None,
    lookback_hours: int = LOOKBACK_HOURS,
) -> list[dict[str, Any]]:
    """Stage 2: Filter articles by 24-48h UTC+8 window and bilingual topic keywords."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    cutoff = ref - datetime.timedelta(hours=lookback_hours)
    future_limit = ref + datetime.timedelta(hours=2)

    kept: list[dict[str, Any]] = []
    for item in raw_articles:
        title_orig = (item.get("title_orig") or "").strip()
        url = (item.get("url") or "").strip()
        if not title_orig or not url:
            continue

        pub_dt = _parse_iso_dt(item.get("published_at", ""), ref)
        if pub_dt < cutoff or pub_dt > future_limit:
            continue

        summary_orig = (item.get("summary_orig") or "").strip()
        topics = classify_topics(title_orig, summary_orig)
        if not topics:
            continue

        enriched = dict(item)
        enriched["published_at"] = pub_dt.isoformat()
        enriched["topics"] = topics
        enriched["normalized_url"] = normalize_url(url)
        kept.append(enriched)

    return kept


def _is_google_news_url(url: str) -> bool:
    return "news.google.com/" in (url or "").lower()


def _native_raw_heat(article: dict[str, Any]) -> int:
    metrics = article.get("native_metrics") or {}
    if "points" in metrics:
        return int(metrics.get("points") or 0) + int(metrics.get("num_comments") or 0) * 2
    if "push_count" in metrics:
        return max(0, int(metrics.get("push_count") or 0))
    return 0


def _merge_duplicate(canonical: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge duplicate article metadata into canonical entry."""
    sources_set = set(canonical.get("mentioned_sources") or [canonical["source_name"]])
    sources_set.add(incoming["source_name"])
    canonical["mentioned_sources"] = sorted(sources_set)
    canonical["mention_count"] = len(sources_set)

    merged_topics = [
        t
        for t in ("privacy", "security", "ai")
        if t in set(canonical.get("topics") or []) | set(incoming.get("topics") or [])
    ]
    canonical["topics"] = merged_topics

    # Prefer direct publisher URL over Google News redirect link
    if _is_google_news_url(canonical.get("url", "")) and not _is_google_news_url(
        incoming.get("url", "")
    ):
        canonical["url"] = incoming["url"]
        canonical["normalized_url"] = incoming.get("normalized_url") or normalize_url(
            incoming["url"]
        )

    # Prefer richer summary
    if len(incoming.get("summary_orig") or "") > len(canonical.get("summary_orig") or ""):
        canonical["summary_orig"] = incoming["summary_orig"]

    # Preserve thumbnail URL if canonical lacks one
    if not canonical.get("image_url") and incoming.get("image_url"):
        canonical["image_url"] = incoming["image_url"]

    # Prefer native heat metrics if incoming has stronger native signal
    if incoming.get("heat_metric_type") == "native":
        if canonical.get("heat_metric_type") != "native" or _native_raw_heat(
            incoming
        ) > _native_raw_heat(canonical):
            canonical["heat_metric_type"] = "native"
            canonical["native_metrics"] = dict(incoming.get("native_metrics") or {})

    # Keep earlier valid publication timestamp
    if incoming.get("published_at") and canonical.get("published_at"):
        if incoming["published_at"] < canonical["published_at"]:
            canonical["published_at"] = incoming["published_at"]


def deduplicate_articles(
    articles: list[dict[str, Any]],
    similarity_threshold: float = 0.86,
) -> list[dict[str, Any]]:
    """Stage 3: Cross-source deduplication by normalized original URL and original title."""
    deduped: list[dict[str, Any]] = []
    url_index: dict[str, int] = {}
    title_index: dict[str, int] = {}
    norm_titles: list[str] = []

    for article in articles:
        norm_url = article.get("normalized_url") or normalize_url(article.get("url", ""))
        norm_title = normalize_title_for_dedup(article.get("title_orig", ""))

        match_idx: int | None = None
        if norm_url and norm_url in url_index:
            match_idx = url_index[norm_url]
        elif norm_title and norm_title in title_index:
            match_idx = title_index[norm_title]
        elif len(norm_title) >= 12:
            for idx, existing_title in enumerate(norm_titles):
                if len(existing_title) < 12:
                    continue
                if abs(len(norm_title) - len(existing_title)) > max(len(norm_title), len(existing_title)) * 0.35:
                    continue
                ratio = difflib.SequenceMatcher(None, norm_title, existing_title).ratio()
                if ratio >= similarity_threshold:
                    match_idx = idx
                    break

        if match_idx is not None:
            _merge_duplicate(deduped[match_idx], article)
            if norm_url:
                url_index[norm_url] = match_idx
            if norm_title:
                title_index[norm_title] = match_idx
        else:
            entry = dict(article)
            entry["normalized_url"] = norm_url
            entry["mentioned_sources"] = [entry["source_name"]]
            entry["mention_count"] = 1
            new_idx = len(deduped)
            deduped.append(entry)
            norm_titles.append(norm_title)
            if norm_url:
                url_index[norm_url] = new_idx
            if norm_title:
                title_index[norm_title] = new_idx

    return deduped


def compute_hot_score(
    article: dict[str, Any],
    reference_now: datetime.datetime | None = None,
    lookback_hours: int = LOOKBACK_HOURS,
) -> tuple[float, str]:
    """Compute normalized hot_score in [0, 100] and human-readable heat_label."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    pub_dt = _parse_iso_dt(article.get("published_at", ""), ref)
    age_hours = max(0.0, (ref - pub_dt).total_seconds() / 3600.0)
    window = max(1.0, float(lookback_hours))
    freshness_ratio = max(0.0, min(1.0, 1.0 - (age_hours / window)))

    metric_type = article.get("heat_metric_type", "cross_source")
    metrics = article.get("native_metrics") or {}

    if metric_type == "native":
        if "points" in metrics:
            points = max(0, int(metrics.get("points") or 0))
            num_comments = max(0, int(metrics.get("num_comments") or 0))
            raw_heat = points + num_comments * 2
            # Logarithmic scaling prevents one viral English post from drowning out Taiwan news
            base = min(92.0, (math.log1p(raw_heat) / math.log1p(1200)) * 92.0)
            score = round(min(100.0, max(0.0, base + freshness_ratio * 8.0)), 1)
            label = f"HN {points} pts / {num_comments} msgs"
            return score, label

        if "push_count" in metrics:
            push_count = max(0, int(metrics.get("push_count") or 0))
            raw_push = str(metrics.get("raw_push") or "").strip()
            base = 15.0 + min(75.0, (math.log1p(push_count) / math.log1p(100)) * 75.0)
            score = round(min(100.0, max(0.0, base + freshness_ratio * 10.0)), 1)
            if raw_push == "爆" or push_count >= 100:
                label = "PTT 爆"
            else:
                label = f"PTT {push_count} 推"
            return score, label

    # Cross-source news RSS / Google News scoring
    mention_count = max(1, int(article.get("mention_count") or 1))
    if mention_count == 1:
        mention_base = 38.0
    elif mention_count == 2:
        mention_base = 62.0
    elif mention_count == 3:
        mention_base = 76.0
    else:
        mention_base = min(86.0, 76.0 + (mention_count - 3) * 5.0)

    topic_bonus = min(4.0, max(0, len(article.get("topics") or []) - 1) * 2.0)
    score = round(min(100.0, max(0.0, mention_base + freshness_ratio * 20.0 + topic_bonus)), 1)

    if mention_count >= 2:
        label = f"{mention_count} 個來源報導"
    elif age_hours <= 12.0:
        label = "單一來源（新）"
    else:
        label = "單一來源"
    return score, label


def score_and_rank_articles(
    articles: list[dict[str, Any]],
    reference_now: datetime.datetime | None = None,
    lookback_hours: int = LOOKBACK_HOURS,
) -> list[dict[str, Any]]:
    """Stage 5a: Compute final normalized hot scores (0-100) and sort articles."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    scored: list[dict[str, Any]] = []
    for article in articles:
        item = dict(article)
        score, label = compute_hot_score(item, reference_now=ref, lookback_hours=lookback_hours)
        item["hot_score"] = score
        item["heat_label"] = label
        scored.append(item)

    scored.sort(key=lambda x: (x["hot_score"], x.get("published_at", "")), reverse=True)
    return scored


TREND_CSV_COLUMNS = (
    "date",
    "total_count",
    "privacy_count",
    "security_count",
    "ai_count",
    "sources_ok_count",
    "sources_total_count",
)


def load_trend_history(csv_path: Path = TREND_HISTORY_PATH) -> list[dict[str, Any]]:
    """Load historical daily volume rows from trend_history.csv sorted by date ascending."""
    if not csv_path.exists():
        return []

    rows_by_date: dict[str, dict[str, Any]] = {}
    try:
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for raw in reader:
                date_val = str(raw.get("date") or "").strip()
                if not date_val:
                    continue
                try:
                    rows_by_date[date_val] = {
                        "date": date_val,
                        "total_count": int(raw.get("total_count") or 0),
                        "privacy_count": int(raw.get("privacy_count") or 0),
                        "security_count": int(raw.get("security_count") or 0),
                        "ai_count": int(raw.get("ai_count") or 0),
                        "sources_ok_count": int(raw.get("sources_ok_count") or 0),
                        "sources_total_count": int(raw.get("sources_total_count") or 0),
                    }
                except ValueError:
                    continue
    except OSError:
        return []

    return [rows_by_date[d] for d in sorted(rows_by_date.keys())]


def update_trend_history(
    date_str: str,
    total_count: int,
    privacy_count: int,
    security_count: int,
    ai_count: int,
    sources_ok_count: int,
    sources_total_count: int,
    csv_path: Path = TREND_HISTORY_PATH,
) -> list[dict[str, Any]]:
    """Idempotently upsert the given UTC+8 date row in trend_history.csv without clearing history."""
    existing = load_trend_history(csv_path=csv_path)
    rows_by_date = {row["date"]: row for row in existing}
    rows_by_date[date_str] = {
        "date": date_str,
        "total_count": int(total_count),
        "privacy_count": int(privacy_count),
        "security_count": int(security_count),
        "ai_count": int(ai_count),
        "sources_ok_count": int(sources_ok_count),
        "sources_total_count": int(sources_total_count),
    }

    ordered_rows = [rows_by_date[d] for d in sorted(rows_by_date.keys())]
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=TREND_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in ordered_rows:
            writer.writerow(row)

    return ordered_rows

