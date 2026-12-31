"""Resilient multi-source collector with thumbnail URL extraction and anti-fake-200 checks."""

from __future__ import annotations

import datetime
import email.utils
import logging
import re
import time
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup

from config import (
    HTTP_HEADERS,
    HTTP_TIMEOUT,
    LOOKBACK_HOURS,
    SUMMARY_MAX_CHARS,
    TZ_UTC8,
    now_utc8,
)
from sources import SourceConfig, build_hn_algolia_url, get_sources

logger = logging.getLogger(__name__)

# Signatures commonly returned by Cloudflare/WAF even under HTTP 200 ("fake HTTP 200")
BLOCKED_SIGNATURES = (
    "sorry, you have been blocked",
    "attention required! | cloudflare",
    "cf-browser-verification",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
    "why have i been blocked",
    "just a moment...",
    "<title>just a moment</title>",
    "cf-chl-bypass",
    "ray id:",
)

_HTTP_URL_RE = re.compile(r"^https?://[^\s\"'<>]+$", flags=re.IGNORECASE)


def strip_html(text: str) -> str:
    """Clean HTML markup into plain single-line text."""
    if not text:
        return ""
    soup = BeautifulSoup(text, "html.parser")
    cleaned = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", cleaned).strip()


def truncate_text(text: str, max_chars: int = SUMMARY_MAX_CHARS) -> str:
    """Truncate plain text cleanly to max_chars (default 200 chars, never storing full body)."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "…"


def validate_http_url(url: Any) -> str | None:
    """Return trimmed http(s) URL if valid, otherwise None."""
    if not url or not isinstance(url, str):
        return None
    candidate = url.strip()
    if _HTTP_URL_RE.match(candidate):
        return candidate
    return None


def extract_rss_image_url(entry: Any) -> str | None:
    """Extract thumbnail URL from RSS/Atom entry without downloading images or fetching full pages.

    Priority:
      1. media_thumbnail
      2. media_content (image medium/type or valid image URL)
      3. enclosures (type starting with image/)
      4. First <img src="..."> inside summary / description / content HTML
    """
    try:
        # 1. media_thumbnail
        thumbnails = entry.get("media_thumbnail") if isinstance(entry, dict) else getattr(entry, "media_thumbnail", None)
        if thumbnails:
            for item in thumbnails:
                if isinstance(item, dict):
                    valid = validate_http_url(item.get("url"))
                    if valid:
                        return valid

        # 2. media_content
        media_contents = entry.get("media_content") if isinstance(entry, dict) else getattr(entry, "media_content", None)
        if media_contents:
            for item in media_contents:
                if not isinstance(item, dict):
                    continue
                medium = str(item.get("medium") or "").lower()
                mime = str(item.get("type") or "").lower()
                if mime and not mime.startswith("image/"):
                    continue
                if medium and medium != "image" and not mime.startswith("image/"):
                    continue
                valid = validate_http_url(item.get("url"))
                if valid:
                    return valid

        # 3. enclosures (type="image/*")
        enclosures = entry.get("enclosures") if isinstance(entry, dict) else getattr(entry, "enclosures", None)
        if enclosures:
            for enc in enclosures:
                if not isinstance(enc, dict):
                    continue
                mime = str(enc.get("type") or "").lower()
                if mime.startswith("image/"):
                    valid = validate_http_url(enc.get("href") or enc.get("url"))
                    if valid:
                        return valid

        # Also check Atom/RSS links with rel="enclosure" and image/* type
        links = entry.get("links") if isinstance(entry, dict) else getattr(entry, "links", None)
        if links:
            for link in links:
                if not isinstance(link, dict):
                    continue
                if str(link.get("rel") or "").lower() == "enclosure" and str(link.get("type") or "").lower().startswith("image/"):
                    valid = validate_http_url(link.get("href"))
                    if valid:
                        return valid

        # 4. First <img src="..."> in summary / description / content HTML
        html_candidates: list[str] = []
        for field_name in ("summary", "description"):
            val = entry.get(field_name) if isinstance(entry, dict) else getattr(entry, field_name, None)
            if isinstance(val, str) and "<img" in val.lower():
                html_candidates.append(val)

        contents = entry.get("content") if isinstance(entry, dict) else getattr(entry, "content", None)
        if contents:
            for block in contents:
                if isinstance(block, dict):
                    val = block.get("value")
                    if isinstance(val, str) and "<img" in val.lower():
                        html_candidates.append(val)

        for html_snippet in html_candidates:
            soup = BeautifulSoup(html_snippet, "html.parser")
            for img in soup.find_all("img"):
                valid = validate_http_url(img.get("src"))
                if valid:
                    return valid
    except Exception:  # noqa: BLE001 — image extraction must never interrupt collection
        return None

    return None


def detect_blocked_response(text: str, expect_xml: bool = False) -> str | None:
    """Detect Cloudflare/WAF blocks or HTML error pages masquerading as HTTP 200."""
    if not text or not text.strip():
        return "Empty response body"

    sample = text[:8000].lower()
    for sig in BLOCKED_SIGNATURES:
        if sig in sample:
            if sig == "ray id:" and "cloudflare" not in sample:
                continue
            return f"Blocked/WAF signature detected: {sig}"

    if "just a moment" in sample and ("cloudflare" in sample or "challenge" in sample):
        return "Blocked/WAF challenge page detected: just a moment"

    if expect_xml:
        stripped = text.lstrip().lower()
        if stripped.startswith("<!doctype html") or stripped.startswith("<html"):
            return "Fake HTTP 200: received HTML page instead of XML/RSS"

    return None


def parse_rss_datetime(entry: Any, fallback_dt: datetime.datetime) -> datetime.datetime:
    """Parse an RSS/Atom entry timestamp into timezone-aware UTC+8 datetime."""
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        struct_val = entry.get(attr) if isinstance(entry, dict) else getattr(entry, attr, None)
        if struct_val:
            try:
                dt_utc = datetime.datetime(
                    struct_val.tm_year,
                    struct_val.tm_mon,
                    struct_val.tm_mday,
                    struct_val.tm_hour,
                    struct_val.tm_min,
                    struct_val.tm_sec,
                    tzinfo=datetime.timezone.utc,
                )
                return dt_utc.astimezone(TZ_UTC8)
            except (TypeError, ValueError):
                pass

    for attr in ("published", "updated", "pubDate"):
        raw = entry.get(attr) if isinstance(entry, dict) else getattr(entry, attr, None)
        if not raw:
            continue
        raw_str = str(raw).strip()
        try:
            dt = email.utils.parsedate_to_datetime(raw_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.astimezone(TZ_UTC8)
        except (TypeError, ValueError):
            pass
        try:
            iso = raw_str.replace("Z", "+00:00")
            dt = datetime.datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.astimezone(TZ_UTC8)
        except ValueError:
            pass

    return fallback_dt


def parse_ptt_push_count(raw_push: str | None) -> int:
    """Parse PTT push badge: '爆'->100, 'X*'->0 (no negative score), numeric->int."""
    if not raw_push:
        return 0
    val = raw_push.strip()
    if not val:
        return 0
    if val == "爆":
        return 100
    if val[0] in ("X", "x"):
        return 0
    try:
        parsed = int(val)
        return max(0, parsed)
    except ValueError:
        return 0


def parse_ptt_date(
    date_str: str,
    reference_now: datetime.datetime | None = None,
) -> datetime.datetime:
    """Parse PTT MM/DD date string with cross-year inference in UTC+8.

    If parsed (month, day) > current UTC+8 (month, day), subtract 1 from year
    so e.g. reading '12/31' on 2027-01-01 resolves to 2026-12-31.
    """
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    match = re.match(r"^\s*(\d{1,2})/(\d{1,2})\s*$", date_str or "")
    if not match:
        return ref

    month = int(match.group(1))
    day = int(match.group(2))
    year = ref.year
    if (month, day) > (ref.month, ref.day):
        year -= 1

    try:
        if (year, month, day) == (ref.year, ref.month, ref.day):
            return ref.replace(microsecond=0)
        return datetime.datetime(year, month, day, 12, 0, 0, tzinfo=TZ_UTC8)
    except ValueError:
        return ref


def _validate_and_parse_rss_xml(text: str) -> tuple[bool, Any, str]:
    """Validate XML/RSS response and distinguish valid empty feeds from broken XML."""
    block_reason = detect_blocked_response(text, expect_xml=True)
    if block_reason:
        return False, None, block_reason

    parsed = feedparser.parse(text)
    entries = list(parsed.entries or [])
    version = getattr(parsed, "version", "") or ""

    if entries:
        return True, parsed, ""

    # Zero entries: verify XML is genuinely a valid RSS/Atom document (not broken XML/HTML)
    try:
        root = ET.fromstring(text.strip().encode("utf-8"))
        tag_name = root.tag.split("}")[-1].lower()
        if tag_name in ("rss", "feed", "rdf"):
            return True, parsed, ""
        return False, None, f"Unexpected XML root element: <{tag_name}>"
    except ET.ParseError as exc:
        if version and not getattr(parsed, "bozo", False):
            return True, parsed, ""
        return False, None, f"XML parse error: {exc}"


def _build_article(
    source: SourceConfig,
    title: str,
    url: str,
    published_at: datetime.datetime,
    summary: str = "",
    image_url: str | None = None,
    heat_metric_type: str = "cross_source",
    native_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a standardized raw article dictionary (summary capped at 200 chars)."""
    clean_title = re.sub(r"\s+", " ", (title or "").strip())
    clean_summary = truncate_text(strip_html(summary), SUMMARY_MAX_CHARS)
    return {
        "source_id": source.id,
        "source_name": source.name,
        "region": source.region,
        "source_type": source.source_type,
        "title_orig": clean_title,
        "summary_orig": clean_summary,
        "image_url": validate_http_url(image_url),
        "url": (url or "").strip(),
        "published_at": published_at.astimezone(TZ_UTC8).isoformat(),
        "heat_metric_type": heat_metric_type,
        "native_metrics": native_metrics or {},
    }


def _http_get(
    session: requests.Session,
    url: str,
    cookies: dict[str, str] | None = None,
) -> requests.Response:
    """Perform a standardized HTTP GET with browser UA, timeout=20, allow_redirects=True."""
    return session.get(
        url,
        headers=HTTP_HEADERS,
        cookies=cookies,
        timeout=HTTP_TIMEOUT,
        allow_redirects=True,
    )


def fetch_rss_url(
    session: requests.Session,
    source: SourceConfig,
    url: str,
    reference_now: datetime.datetime,
) -> tuple[str, list[dict[str, Any]], str]:
    """Fetch and parse a standard RSS/Atom or Google News RSS endpoint."""
    try:
        resp = _http_get(session, url)
    except requests.RequestException as exc:
        return "fail", [], f"Request error: {exc}"

    if resp.status_code != 200:
        return "fail", [], f"HTTP {resp.status_code}"

    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.apparent_encoding or "utf-8"

    is_valid, parsed, err = _validate_and_parse_rss_xml(resp.text)
    if not is_valid:
        return "fail", [], err

    items: list[dict[str, Any]] = []
    for entry in parsed.entries:
        title = entry.get("title", "").strip()
        link = entry.get("link", "").strip()
        if not title or not link:
            continue
        summary = entry.get("summary") or entry.get("description") or ""
        image_url = extract_rss_image_url(entry)
        pub_dt = parse_rss_datetime(entry, reference_now)
        items.append(
            _build_article(
                source=source,
                title=title,
                url=link,
                published_at=pub_dt,
                summary=summary,
                image_url=image_url,
                heat_metric_type="cross_source",
            )
        )

    if not items:
        return "ok_empty", [], ""
    return "ok", items, ""


def _fetch_infosec_tw_web(
    session: requests.Session,
    source: SourceConfig,
    web_url: str,
    reference_now: datetime.datetime,
) -> tuple[str, list[dict[str, Any]], str]:
    """Fallback HTML scraper for Information Security Taiwan article list."""
    try:
        resp = _http_get(session, web_url)
    except requests.RequestException as exc:
        return "fail", [], f"Web request error: {exc}"

    if resp.status_code != 200:
        return "fail", [], f"Web HTTP {resp.status_code}"

    block_reason = detect_blocked_response(resp.text, expect_xml=False)
    if block_reason:
        return "fail", [], block_reason

    soup = BeautifulSoup(resp.text, "html.parser")
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if "article_detail" not in href.lower() and "/article/" not in href.lower():
            continue
        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if len(title) < 6:
            continue
        full_url = urljoin(web_url, href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        pub_dt = reference_now
        parent_text = anchor.parent.get_text(" ", strip=True) if anchor.parent else ""
        date_match = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", parent_text)
        if date_match:
            try:
                pub_dt = datetime.datetime(
                    int(date_match.group(1)),
                    int(date_match.group(2)),
                    int(date_match.group(3)),
                    12,
                    0,
                    0,
                    tzinfo=TZ_UTC8,
                )
            except ValueError:
                pub_dt = reference_now

        items.append(
            _build_article(
                source=source,
                title=title,
                url=full_url,
                published_at=pub_dt,
                summary="",
                image_url=None,
                heat_metric_type="cross_source",
            )
        )
        if len(items) >= 30:
            break

    if not items:
        return "fail", [], "No article links matched on web page"
    return "ok", items, ""


def fetch_infosec_tw(
    session: requests.Session,
    source: SourceConfig,
    reference_now: datetime.datetime,
) -> tuple[str, list[dict[str, Any]], str, bool]:
    """Fetch 資安人 via official RSS/web first, then fall back to Google News RSS."""
    rss_candidates = source.extra.get("rss_candidates") or [source.url]
    errors: list[str] = []

    for rss_url in rss_candidates:
        status, items, err = fetch_rss_url(session, source, rss_url, reference_now)
        if status == "ok" and items:
            return status, items, "", False
        if err:
            errors.append(f"RSS({rss_url}): {err}")

    web_url = source.extra.get("web_url")
    if web_url:
        status, items, err = _fetch_infosec_tw_web(session, source, web_url, reference_now)
        if status == "ok" and items:
            return status, items, "", False
        if err:
            errors.append(f"Web({web_url}): {err}")

    if source.fallback_url:
        fb_status, fb_items, fb_err = fetch_rss_url(
            session, source, source.fallback_url, reference_now
        )
        if fb_status in ("ok", "ok_empty"):
            note = (
                f"Used Google News RSS fallback ({'; '.join(errors[:2])})"
                if errors
                else "Used Google News RSS fallback"
            )
            return fb_status, fb_items, note, True
        errors.append(f"GoogleNewsFallback: {fb_err}")

    return "fail", [], "; ".join(errors) or "All fetch strategies failed", False


def _parse_ptt_page(
    html: str,
    source: SourceConfig,
    reference_now: datetime.datetime,
    skip_pinned: bool = True,
) -> tuple[bool, list[dict[str, Any]], str | None, str]:
    """Parse a single PTT board HTML page into articles and optional previous-page URL."""
    block_reason = detect_blocked_response(html, expect_xml=False)
    if block_reason:
        return False, [], None, block_reason

    soup = BeautifulSoup(html, "html.parser")
    container = soup.find("div", class_="r-list-container")
    if container is None:
        return False, [], None, "PTT page missing r-list-container (possible block or layout error)"

    prev_url: str | None = None
    for a in soup.select("div.btn-group-paging a"):
        if "上頁" in a.get_text():
            href = a.get("href")
            if href:
                prev_url = urljoin("https://www.ptt.cc", href)
            break

    items: list[dict[str, Any]] = []
    for child in container.children:
        if not getattr(child, "name", None):
            continue
        classes = child.get("class") or []
        if skip_pinned and "r-list-sep" in classes:
            break
        if "r-ent" not in classes:
            continue

        title_div = child.find("div", class_="title")
        link_tag = title_div.find("a", href=True) if title_div else None
        if not link_tag:
            continue

        title = link_tag.get_text(" ", strip=True)
        href = link_tag["href"].strip()
        full_url = urljoin("https://www.ptt.cc", href)

        nrec_div = child.find("div", class_="nrec")
        raw_push = nrec_div.get_text(strip=True) if nrec_div else ""
        push_count = parse_ptt_push_count(raw_push)

        date_div = child.find("div", class_="date")
        date_str = date_div.get_text(strip=True) if date_div else ""
        pub_dt = parse_ptt_date(date_str, reference_now)

        author_div = child.find("div", class_="author")
        author = author_div.get_text(strip=True) if author_div else ""
        summary = f"PTT {source.board} 看板貼文（作者：{author}，日期：{date_str}）" if author else ""

        items.append(
            _build_article(
                source=source,
                title=title,
                url=full_url,
                published_at=pub_dt,
                summary=summary,
                image_url=None,
                heat_metric_type="native",
                native_metrics={
                    "push_count": push_count,
                    "raw_push": raw_push or "0",
                    "board": source.board,
                },
            )
        )

    return True, items, prev_url, ""


def fetch_ptt_board(
    session: requests.Session,
    source: SourceConfig,
    reference_now: datetime.datetime,
) -> tuple[str, list[dict[str, Any]], str]:
    """Fetch a public PTT board with over18 cookie and optional 1-page lookback."""
    cookies = {"over18": "1"}
    try:
        resp = _http_get(session, source.url, cookies=cookies)
    except requests.RequestException as exc:
        return "fail", [], f"PTT request error: {exc}"

    if resp.status_code != 200:
        return "fail", [], f"PTT HTTP {resp.status_code}"

    ok, items, prev_url, err = _parse_ptt_page(
        resp.text, source, reference_now, skip_pinned=True
    )
    if not ok:
        return "fail", [], err

    min_articles = int(source.extra.get("min_articles", 15))
    max_extra_pages = int(source.extra.get("max_extra_pages", 1))

    pages_fetched = 0
    current_prev = prev_url
    while len(items) < min_articles and current_prev and pages_fetched < max_extra_pages:
        try:
            prev_resp = _http_get(session, current_prev, cookies=cookies)
            if prev_resp.status_code != 200:
                break
            p_ok, p_items, next_prev, _ = _parse_ptt_page(
                prev_resp.text, source, reference_now, skip_pinned=False
            )
            if not p_ok:
                break
            items.extend(p_items)
            current_prev = next_prev
            pages_fetched += 1
        except requests.RequestException:
            break

    if not items:
        return "ok_empty", [], ""
    return "ok", items, ""


def fetch_hn_algolia(
    session: requests.Session,
    source: SourceConfig,
    reference_now: datetime.datetime,
    lookback_hours: int = LOOKBACK_HOURS,
) -> tuple[str, list[dict[str, Any]], str]:
    """Fetch Hacker News stories from Algolia search_by_date API over HTTPS."""
    cutoff_ts = int((reference_now - datetime.timedelta(hours=lookback_hours)).timestamp())
    hits_per_page = int(source.extra.get("hits_per_page", 50))
    queries = source.queries or ("privacy", "cybersecurity", "data breach", "AI", "LLM")

    seen_ids: set[str] = set()
    items: list[dict[str, Any]] = []
    succeeded_queries = 0
    errors: list[str] = []

    for query in queries:
        api_url = build_hn_algolia_url(
            query=query,
            cutoff_timestamp=cutoff_ts,
            hits_per_page=hits_per_page,
        )
        try:
            resp = _http_get(session, api_url)
        except requests.RequestException as exc:
            errors.append(f"{query}: {exc}")
            continue

        if resp.status_code != 200:
            errors.append(f"{query}: HTTP {resp.status_code}")
            continue

        block_reason = detect_blocked_response(resp.text, expect_xml=False)
        if block_reason:
            errors.append(f"{query}: {block_reason}")
            continue

        try:
            payload = resp.json()
        except ValueError as exc:
            errors.append(f"{query}: Invalid JSON ({exc})")
            continue

        if not isinstance(payload, dict) or "hits" not in payload:
            errors.append(f"{query}: Missing 'hits' in JSON response")
            continue

        succeeded_queries += 1
        for hit in payload.get("hits") or []:
            object_id = str(hit.get("objectID") or "").strip()
            if not object_id or object_id in seen_ids:
                continue
            seen_ids.add(object_id)

            title = (hit.get("title") or hit.get("story_title") or "").strip()
            if not title:
                continue

            story_url = (hit.get("url") or "").strip() or (
                f"https://news.ycombinator.com/item?id={object_id}"
            )

            created_i = hit.get("created_at_i")
            if isinstance(created_i, (int, float)):
                pub_dt = datetime.datetime.fromtimestamp(
                    created_i, tz=datetime.timezone.utc
                ).astimezone(TZ_UTC8)
            else:
                pub_dt = reference_now

            points = max(0, int(hit.get("points") or 0))
            num_comments = max(0, int(hit.get("num_comments") or 0))
            story_text = hit.get("story_text") or ""

            items.append(
                _build_article(
                    source=source,
                    title=title,
                    url=story_url,
                    published_at=pub_dt,
                    summary=story_text,
                    image_url=None,
                    heat_metric_type="native",
                    native_metrics={
                        "points": points,
                        "num_comments": num_comments,
                        "hn_id": object_id,
                    },
                )
            )

    if succeeded_queries == 0:
        return "fail", [], "; ".join(errors) or "All HN Algolia queries failed"
    if not items:
        return "ok_empty", [], "; ".join(errors)
    return "ok", items, "; ".join(errors)


def collect_source(
    source: SourceConfig,
    session: requests.Session | None = None,
    reference_now: datetime.datetime | None = None,
    lookback_hours: int = LOOKBACK_HOURS,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Collect articles from a single configured source with full error isolation."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    started = time.monotonic()

    if not source.enabled:
        return (
            {
                "id": source.id,
                "name": source.name,
                "region": source.region,
                "source_type": source.source_type,
                "enabled": False,
                "status": "disabled",
                "count": 0,
                "fallback_used": False,
                "message": source.disabled_reason,
                "elapsed_sec": 0.0,
            },
            [],
        )

    own_session = session is None
    sess = session or requests.Session()
    fallback_used = False
    try:
        if source.fetch_type in ("rss", "google_news_rss"):
            status, items, message = fetch_rss_url(sess, source, source.url, ref)
            if status == "fail" and source.fallback_url:
                fb_status, fb_items, fb_err = fetch_rss_url(
                    sess, source, source.fallback_url, ref
                )
                if fb_status in ("ok", "ok_empty"):
                    status = fb_status
                    items = fb_items
                    fallback_used = True
                    message = f"Primary failed ({message}); used Google News RSS fallback"
                else:
                    message = f"{message}; fallback failed ({fb_err})"
        elif source.fetch_type == "infosec_tw":
            status, items, message, fallback_used = fetch_infosec_tw(sess, source, ref)
        elif source.fetch_type == "ptt":
            status, items, message = fetch_ptt_board(sess, source, ref)
        elif source.fetch_type == "hn_algolia":
            status, items, message = fetch_hn_algolia(
                sess, source, ref, lookback_hours=lookback_hours
            )
        else:
            status, items, message = "fail", [], f"Unsupported fetch_type: {source.fetch_type}"
    except Exception as exc:  # noqa: BLE001 — graceful degradation required
        logger.exception("Unexpected error collecting source %s", source.id)
        status, items, message = "fail", [], f"Unexpected error: {exc}"
    finally:
        if own_session:
            sess.close()

    elapsed = round(time.monotonic() - started, 2)
    status_record = {
        "id": source.id,
        "name": source.name,
        "region": source.region,
        "source_type": source.source_type,
        "enabled": True,
        "status": status,  # "ok" | "ok_empty" | "fail"
        "count": len(items),
        "fallback_used": fallback_used,
        "message": message,
        "elapsed_sec": elapsed,
    }
    return status_record, items


def collect_all_sources(
    sources: list[SourceConfig] | None = None,
    session: requests.Session | None = None,
    reference_now: datetime.datetime | None = None,
    lookback_hours: int = LOOKBACK_HOURS,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collect articles across all configured sources; single failures never abort the run."""
    source_list = sources if sources is not None else get_sources()
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    own_session = session is None
    sess = session or requests.Session()

    statuses: list[dict[str, Any]] = []
    all_articles: list[dict[str, Any]] = []
    try:
        for src in source_list:
            status_rec, items = collect_source(
                src, session=sess, reference_now=ref, lookback_hours=lookback_hours
            )
            statuses.append(status_rec)
            all_articles.extend(items)
            logger.info(
                "[%s] status=%s count=%d fallback=%s (%ss) %s",
                src.id,
                status_rec["status"],
                status_rec["count"],
                status_rec["fallback_used"],
                status_rec["elapsed_sec"],
                status_rec["message"],
            )
    finally:
        if own_session:
            sess.close()

    return statuses, all_articles
