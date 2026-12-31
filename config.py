"""Global configuration and timezone utilities for Daily Tech Radar."""

from __future__ import annotations

import datetime
import os
from pathlib import Path

# Unified UTC+8 timezone using Python stdlib only (no tzdata dependency on CI runners)
TZ_UTC8 = datetime.timezone(datetime.timedelta(hours=8))

# Directory layout
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = BASE_DIR / "reports"
DOCS_DIR = BASE_DIR / "docs"
TRANSLATION_CACHE_PATH = DATA_DIR / "translation_cache.json"
TREND_HISTORY_PATH = DATA_DIR / "trend_history.csv"

# HTTP client defaults
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
HTTP_TIMEOUT = 20
HTTP_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}

# Time window, summary length & cache settings
LOOKBACK_HOURS = int(os.environ.get("RADAR_LOOKBACK_HOURS", "48"))
TRANSLATION_CACHE_DAYS = 7
SUMMARY_MAX_CHARS = 200

# Gemini translation & daily summary settings
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
TRANSLATION_BATCH_SIZE = 18

# Topic display metadata
TOPIC_META = {
    "privacy": {"label": "個資", "order": 1},
    "security": {"label": "資安", "order": 2},
    "ai": {"label": "AI", "order": 3},
}


def parse_bool_env(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable safely."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def is_card_translation_enabled() -> bool:
    """Return whether per-card Gemini translation is enabled (default: False)."""
    return parse_bool_env("ENABLE_CARD_TRANSLATION", default=False)


def now_utc8() -> datetime.datetime:
    """Return current timezone-aware datetime in UTC+8."""
    return datetime.datetime.now(TZ_UTC8)


def ensure_output_dirs() -> None:
    """Create output directories if they do not yet exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
