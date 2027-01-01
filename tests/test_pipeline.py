"""Comprehensive unit and integration tests for Daily Tech Radar."""

from __future__ import annotations

import datetime
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlsplit

import yaml

from build_dashboard import build_outputs
from collector import (
    collect_source,
    detect_blocked_response,
    extract_rss_image_url,
    fetch_hn_algolia,
    fetch_infosec_tw,
    fetch_ptt_board,
    fetch_rss_url,
    parse_ptt_date,
    parse_ptt_push_count,
)
from config import BASE_DIR, SUMMARY_MAX_CHARS, TZ_UTC8
from processor import (
    TREND_CSV_COLUMNS,
    classify_topics,
    compute_hot_score,
    deduplicate_articles,
    filter_and_classify,
    load_trend_history,
    normalize_url,
    score_and_rank_articles,
    update_trend_history,
)
from sources import (
    HN_ALGOLIA_ENDPOINT,
    SourceConfig,
    build_google_news_rss_url,
    build_hn_algolia_url,
    get_sources,
)
from summarizer import NO_ACTIVITY_MESSAGE, generate_daily_highlights
from translator import detect_title_language, load_and_prune_cache, translate_articles


class FakeResponse:
    """Minimal requests.Response stub for deterministic offline testing."""

    def __init__(
        self,
        text: str = "",
        status_code: int = 200,
        json_data: Any = None,
        encoding: str = "utf-8",
    ) -> None:
        self.text = text if json_data is None else json.dumps(json_data, ensure_ascii=False)
        self.status_code = status_code
        self._json_data = json_data
        self.encoding = encoding
        self.apparent_encoding = encoding

    def json(self) -> Any:
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Stub requests.Session capturing URLs, cookies, and POST calls."""

    def __init__(self, get_handler=None, post_handler=None) -> None:
        self.get_handler = get_handler
        self.post_handler = post_handler
        self.get_calls: list[dict[str, Any]] = []
        self.post_calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.get_calls.append({"url": url, "kwargs": kwargs})
        if self.get_handler:
            return self.get_handler(url, kwargs)
        return FakeResponse(status_code=404)

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.post_calls.append({"url": url, "kwargs": kwargs})
        if self.post_handler:
            return self.post_handler(url, kwargs)
        return FakeResponse(status_code=500)

    def close(self) -> None:
        return None


# --- 1. URL Encoding, Source Config, RSS ok_empty, Fake HTTP 200 & Fallbacks ---


def test_google_news_url_encoding_and_source_config() -> None:
    query = "site:dcard.tw (資安 OR 個資 OR AI)"
    url = build_google_news_rss_url(query)
    assert f"q={quote_plus(query)}" in url
    assert "hl=zh-TW" in url
    assert "gl=TW" in url
    assert "ceid=TW:zh-Hant" in url
    assert "資安" not in url
    assert " " not in url

    sources = {s.id: s for s in get_sources()}
    enabled_sources = [s for s in sources.values() if s.enabled]
    assert len(enabled_sources) >= 20
    assert len(enabled_sources) == 36

    # Verify every configured source has valid structure and HTTPS URL
    for s in sources.values():
        assert s.id and s.name
        assert s.region in ("taiwan", "international")
        assert s.source_type in ("media", "community")
        assert s.url.startswith("https://"), f"Non-HTTPS URL on {s.id}: {s.url}"

    # Taiwan expanded sources including LTN, TechNews, BusinessNext, TWCERT/CC
    for tw_id in (
        "infosec_tw",
        "twcert_news",
        "twcert_tvn",
        "ptt_tech_job",
        "ptt_soft_job",
        "ptt_ai_art",
        "mobile01_gnews",
        "dcard_gnews",
        "ithome",
        "cna_tech",
        "ltn_all",
        "technews",
        "bnext_gnews",
    ):
        assert sources[tw_id].enabled is True
        assert sources[tw_id].region == "taiwan"

    assert sources["dcard_direct"].enabled is False
    assert "Cloudflare" in sources["dcard_direct"].disabled_reason
    assert "site%3Ainformationsecurity.com.tw" in sources["infosec_tw"].fallback_url

    # Expanded international security & AI enabled-by-default sources
    for enabled_id in (
        "bleepingcomputer",
        "the_hacker_news",
        "cisa_news",
        "krebs_on_security",
        "the_record",
        "hackread",
        "dark_reading",
        "securityweek",
        "unit42",
        "microsoft_security_blog",
        "google_project_zero",
        "sans_isc",
        "cso_online",
        "openai_news",
        "google_deepmind",
        "google_ai_blog",
        "huggingface_blog",
        "the_verge_ai",
        "mit_tech_review_ai",
        "techcrunch_ai",
        "ars_technica_ai",
        "marktechpost",
        "hacker_news",
    ):
        assert sources[enabled_id].enabled is True
        assert sources[enabled_id].region == "international"

    # arXiv cs.AI remains intentionally disabled to avoid flooding news feed
    assert sources["arxiv_cs_ai"].enabled is False


def test_rss_thumbnail_extraction_priority_and_summary_truncation() -> None:
    # Priority 1: media_thumbnail wins over media_content, enclosure, and HTML img
    entry_thumb = {
        "media_thumbnail": [{"url": "https://cdn.example.com/thumb.jpg"}],
        "media_content": [{"url": "https://cdn.example.com/content.jpg", "medium": "image"}],
        "enclosures": [{"href": "https://cdn.example.com/enc.jpg", "type": "image/jpeg"}],
        "summary": '<p><img src="https://cdn.example.com/inline.jpg"/> text</p>',
    }
    assert extract_rss_image_url(entry_thumb) == "https://cdn.example.com/thumb.jpg"

    # Priority 2: media_content
    entry_mc = {
        "media_content": [
            {"url": "https://cdn.example.com/video.mp4", "type": "video/mp4"},
            {"url": "https://cdn.example.com/hero.png", "type": "image/png"},
        ],
    }
    assert extract_rss_image_url(entry_mc) == "https://cdn.example.com/hero.png"

    # Priority 3: enclosures with image/*
    entry_enc = {
        "enclosures": [
            {"href": "https://cdn.example.com/audio.mp3", "type": "audio/mpeg"},
            {"href": "https://cdn.example.com/cover.webp", "type": "image/webp"},
        ]
    }
    assert extract_rss_image_url(entry_enc) == "https://cdn.example.com/cover.webp"

    # Priority 4: first valid http(s) <img src> in summary HTML (rejects data:/javascript:)
    entry_html = {
        "summary": '<img src="javascript:alert(1)"/><img src="data:image/png;base64,AAA"/><img src="https://img.example.com/a.jpg"/>'
    }
    assert extract_rss_image_url(entry_html) == "https://img.example.com/a.jpg"

    # Missing image -> None
    assert extract_rss_image_url({"summary": "<p>No image here</p>"}) is None

    # End-to-end RSS XML parsing: extracts media:thumbnail & inline img, caps summary at 200 chars
    long_text = "Security advisory details about zero-day patch. " * 12
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
      <channel>
        <title>Thumbnail Feed</title>
        <item>
          <title>Critical Vulnerability Patched</title>
          <link>https://news.example.com/1</link>
          <pubDate>Thu, 31 Dec 2026 02:00:00 GMT</pubDate>
          <media:thumbnail url="https://cdn.example.com/pic1.jpg" />
          <description><![CDATA[<p>{long_text}</p>]]></description>
        </item>
        <item>
          <title>AI Governance Update</title>
          <link>https://news.example.com/2</link>
          <pubDate>Thu, 31 Dec 2026 02:05:00 GMT</pubDate>
          <description><![CDATA[<p><img src="https://cdn.example.com/inline2.png" />Short AI summary</p>]]></description>
        </item>
        <item>
          <title>Plain Text Privacy News</title>
          <link>https://news.example.com/3</link>
          <pubDate>Thu, 31 Dec 2026 02:10:00 GMT</pubDate>
          <description><![CDATA[No image in this item]]></description>
        </item>
      </channel>
    </rss>"""

    src = SourceConfig(
        id="thumb_test",
        name="Thumb Test",
        region="international",
        source_type="media",
        fetch_type="rss",
        url="https://news.example.com/feed.xml",
    )
    sess = FakeSession(get_handler=lambda u, kw: FakeResponse(text=rss_xml, status_code=200))
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    status, items, _ = fetch_rss_url(sess, src, src.url, ref_now)
    assert status == "ok"
    assert len(items) == 3
    assert items[0]["image_url"] == "https://cdn.example.com/pic1.jpg"
    assert len(items[0]["summary_orig"]) <= SUMMARY_MAX_CHARS
    assert items[1]["image_url"] == "https://cdn.example.com/inline2.png"
    assert items[2]["image_url"] is None


def test_empty_valid_rss_marked_ok_empty_not_fail() -> None:
    empty_rss = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel>'
        "<title>Google News - Empty</title>"
        "<link>https://news.google.com</link>"
        "<description>No items today</description>"
        "</channel></rss>"
    )
    src = SourceConfig(
        id="dcard_gnews",
        name="Dcard",
        region="taiwan",
        source_type="community",
        fetch_type="google_news_rss",
        url=build_google_news_rss_url("site:dcard.tw (資安 OR 個資 OR AI)"),
    )
    session = FakeSession(get_handler=lambda u, kw: FakeResponse(text=empty_rss, status_code=200))
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)

    status, items, err = fetch_rss_url(session, src, src.url, ref_now)
    assert status == "ok_empty"
    assert items == []
    assert err == ""


def test_fake_http_200_cloudflare_and_broken_xml_marked_fail() -> None:
    cf_html = "<html><head><title>Just a moment...</title></head><body>Sorry, you have been blocked by Cloudflare</body></html>"
    assert detect_blocked_response(cf_html, expect_xml=True) is not None

    src = SourceConfig(
        id="test_rss",
        name="Test RSS",
        region="international",
        source_type="media",
        fetch_type="rss",
        url="https://example.com/feed.xml",
    )
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)

    sess_cf = FakeSession(get_handler=lambda u, kw: FakeResponse(text=cf_html, status_code=200))
    status, items, _ = fetch_rss_url(sess_cf, src, src.url, ref_now)
    assert status == "fail"
    assert items == []

    sess_broken = FakeSession(
        get_handler=lambda u, kw: FakeResponse(text="<not-valid-xml><broken>", status_code=200)
    )
    status2, _, _ = fetch_rss_url(sess_broken, src, src.url, ref_now)
    assert status2 == "fail"


def test_infosec_tw_falls_back_to_google_news_rss() -> None:
    sources = {s.id: s for s in get_sources()}
    infosec = sources["infosec_tw"]
    gnews_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>資安人 GNews</title>
      <item>
        <title>資安人報導：企業零信任架構部署指南</title>
        <link>https://www.informationsecurity.com.tw/article/article_detail.aspx?aid=99999</link>
        <pubDate>Thu, 31 Dec 2026 02:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    def handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if "news.google.com" in url:
            return FakeResponse(text=gnews_xml, status_code=200)
        return FakeResponse(text="<html>Sorry, you have been blocked</html>", status_code=200)

    session = FakeSession(get_handler=handler)
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    status, items, _, fallback_used = fetch_infosec_tw(session, infosec, ref_now)

    assert status == "ok"
    assert fallback_used is True
    assert len(items) == 1
    assert "零信任" in items[0]["title_orig"]


# --- 2. Bilingual Keywords, Word Boundaries (\bAI\b), and Cross-source Dedup ---


def test_word_boundary_prevents_false_positives_and_keeps_english_pre_translation() -> None:
    assert classify_topics("He said the main mail server in Taiwan runs daily") == []
    assert classify_topics("Wait for the train schedule update") == []

    assert "ai" in classify_topics("Open-weight LLM and AI agents released today")
    assert "ai" in classify_topics("台灣AI產業導入新標準")
    assert "security" in classify_topics("Critical CVE-2026-9999 XSS and DDoS mitigation")
    assert set(classify_topics("Major data breach exposes PII and triggers cybersecurity probe")) == {
        "privacy",
        "security",
    }
    assert set(classify_topics("企業個資外洩事件引發資安法規與 AI 監管討論")) == {
        "privacy",
        "security",
        "ai",
    }


def test_url_normalization_and_cross_source_dedup() -> None:
    u1 = "https://www.example.com/news/breach-2026/?utm_source=rss&utm_medium=feed&id=42#top"
    u2 = "https://example.com/news/breach-2026?id=42&fbclid=abc123"
    assert normalize_url(u1) == normalize_url(u2) == "https://example.com/news/breach-2026?id=42"

    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    raw = [
        {
            "source_id": "bleepingcomputer",
            "source_name": "BleepingComputer",
            "region": "international",
            "source_type": "media",
            "title_orig": "Critical ransomware campaign targets global hospitals",
            "summary_orig": "Details on the ransomware breach.",
            "image_url": None,
            "url": u1,
            "published_at": (ref_now - datetime.timedelta(hours=3)).isoformat(),
            "heat_metric_type": "cross_source",
            "native_metrics": {},
        },
        {
            "source_id": "the_hacker_news",
            "source_name": "The Hacker News",
            "region": "international",
            "source_type": "media",
            "title_orig": "Critical ransomware campaign targets global hospitals",
            "summary_orig": "Extended analysis on the global ransomware breach and data leak.",
            "image_url": "https://img.example.com/breach.jpg",
            "url": u2,
            "published_at": (ref_now - datetime.timedelta(hours=2)).isoformat(),
            "heat_metric_type": "cross_source",
            "native_metrics": {},
        },
        {
            "source_id": "ithome",
            "source_name": "iThome",
            "region": "taiwan",
            "source_type": "media",
            "title_orig": "舊新聞：勒索軟體攻擊",
            "summary_orig": "",
            "image_url": None,
            "url": "https://www.ithome.com.tw/news/old",
            "published_at": (ref_now - datetime.timedelta(hours=72)).isoformat(),
            "heat_metric_type": "cross_source",
            "native_metrics": {},
        },
    ]

    filtered = filter_and_classify(raw, reference_now=ref_now, lookback_hours=48)
    assert len(filtered) == 2

    deduped = deduplicate_articles(filtered)
    assert len(deduped) == 1
    assert deduped[0]["mention_count"] == 2
    assert deduped[0]["image_url"] == "https://img.example.com/breach.jpg"
    assert set(deduped[0]["mentioned_sources"]) == {"BleepingComputer", "The Hacker News"}


# --- 3. PTT Push Count, Cross-Year Date Inference, Over18 Cookie & Prev Page ---


def test_ptt_push_count_and_cross_year_date() -> None:
    assert parse_ptt_push_count("爆") == 100
    assert parse_ptt_push_count("35") == 35
    assert parse_ptt_push_count(" 8 ") == 8
    assert parse_ptt_push_count("X1") == 0
    assert parse_ptt_push_count("XX") == 0
    assert parse_ptt_push_count("X9") == 0
    assert parse_ptt_push_count("") == 0

    new_year_now = datetime.datetime(2027, 1, 1, 8, 0, 0, tzinfo=TZ_UTC8)
    dt_dec31 = parse_ptt_date("12/31", reference_now=new_year_now)
    assert dt_dec31.year == 2026
    assert (dt_dec31.month, dt_dec31.day) == (12, 31)
    assert dt_dec31.tzinfo == TZ_UTC8

    dt_jan01 = parse_ptt_date(" 1/01", reference_now=new_year_now)
    assert dt_jan01.year == 2027
    assert (dt_jan01.month, dt_jan01.day) == (1, 1)


def test_ptt_fetch_over18_and_prev_page_lookback() -> None:
    page1_html = """
    <html><body>
      <div class="btn-group btn-group-paging">
        <a class="btn wide" href="/bbs/Tech_Job/index3999.html">&lsaquo; 上頁</a>
      </div>
      <div class="r-list-container action-bar-margin bbs-screen">
        <div class="r-ent">
          <div class="nrec"><span class="hl f1">爆</span></div>
          <div class="title"><a href="/bbs/Tech_Job/M.1700000001.A.111.html">[討論] 台灣科技業導入 AI 資安審查</a></div>
          <div class="meta"><div class="author">dev1</div><div class="date">12/31</div></div>
        </div>
        <div class="r-ent">
          <div class="nrec"><span class="hl f0">X5</span></div>
          <div class="title"><a href="/bbs/Tech_Job/M.1700000002.A.222.html">[抱怨] 公司個資管理太鬆散</a></div>
          <div class="meta"><div class="author">dev2</div><div class="date"> 1/01</div></div>
        </div>
        <div class="r-list-sep"></div>
        <div class="r-ent">
          <div class="nrec"><span class="hl f2">10</span></div>
          <div class="title"><a href="/bbs/Tech_Job/M.1600000000.A.000.html">[公告] 版規（置底應略過）</a></div>
          <div class="meta"><div class="author">mod</div><div class="date"> 5/01</div></div>
        </div>
      </div>
    </body></html>
    """
    page2_html = """
    <html><body>
      <div class="r-list-container action-bar-margin bbs-screen">
        <div class="r-ent">
          <div class="nrec"><span class="hl f3">35</span></div>
          <div class="title"><a href="/bbs/Tech_Job/M.1700000000.A.001.html">[情報] LLM 工程師面試心得</a></div>
          <div class="meta"><div class="author">dev3</div><div class="date">12/31</div></div>
        </div>
      </div>
    </body></html>
    """

    def handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        assert kwargs.get("cookies") == {"over18": "1"}
        assert kwargs.get("timeout") == 20
        assert kwargs.get("allow_redirects") is True
        if "index3999" in url:
            return FakeResponse(text=page2_html, status_code=200)
        return FakeResponse(text=page1_html, status_code=200)

    src = [s for s in get_sources() if s.id == "ptt_tech_job"][0]
    session = FakeSession(get_handler=handler)
    ref_now = datetime.datetime(2027, 1, 1, 8, 0, 0, tzinfo=TZ_UTC8)

    status, items, _ = fetch_ptt_board(session, src, ref_now)
    assert status == "ok"
    assert len(session.get_calls) == 2
    assert len(items) == 3
    pushes = {i["title_orig"]: i["native_metrics"]["push_count"] for i in items}
    assert pushes["[討論] 台灣科技業導入 AI 資安審查"] == 100
    assert pushes["[抱怨] 公司個資管理太鬆散"] == 0
    assert pushes["[情報] LLM 工程師面試心得"] == 35
    dec31_item = [i for i in items if "AI 資安審查" in i["title_orig"]][0]
    assert dec31_item["published_at"].startswith("2026-12-31")


# --- 4. Hacker News Algolia Params & Normalized 0-100 Hot Score ---


def test_hn_algolia_params_and_normalized_hot_score_range() -> None:
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    cutoff_ts = int((ref_now - datetime.timedelta(hours=48)).timestamp())

    url = build_hn_algolia_url("data breach", cutoff_ts, hits_per_page=50)
    assert url.startswith(HN_ALGOLIA_ENDPOINT)
    assert url.startswith("https://")
    qs = parse_qs(urlsplit(url).query)
    assert qs["tags"] == ["story"]
    assert qs["hitsPerPage"] == ["50"]
    assert qs["numericFilters"] == [f"created_at_i>{cutoff_ts}"]
    assert qs["query"] == ["data breach"]

    hn_payload = {
        "hits": [
            {
                "objectID": "42001",
                "title": "Massive CVE zero-day vulnerability in enterprise VPN",
                "url": "https://example.org/vpn-zero-day",
                "points": 245,
                "num_comments": 82,
                "created_at_i": int((ref_now - datetime.timedelta(hours=4)).timestamp()),
            },
            {
                "objectID": "42002",
                "title": "Extreme viral AI benchmark post",
                "url": "https://example.org/ai-viral",
                "points": 50000,
                "num_comments": 12000,
                "created_at_i": int((ref_now - datetime.timedelta(hours=1)).timestamp()),
            },
        ]
    }

    src = [s for s in get_sources() if s.id == "hacker_news"][0]
    session = FakeSession(get_handler=lambda u, kw: FakeResponse(json_data=hn_payload, status_code=200))
    status, items, _ = fetch_hn_algolia(session, src, ref_now, lookback_hours=48)
    assert status == "ok"
    assert len(items) == 2
    assert len(session.get_calls) == 5
    for call in session.get_calls:
        parsed_qs = parse_qs(urlsplit(call["url"]).query)
        assert parsed_qs["tags"] == ["story"]
        assert parsed_qs["hitsPerPage"] == ["50"]
        assert parsed_qs["numericFilters"][0].startswith("created_at_i>")

    samples = [
        items[0],
        items[1],
        {
            "source_id": "ptt_tech_job",
            "source_name": "PTT Tech_Job",
            "published_at": (ref_now - datetime.timedelta(hours=3)).isoformat(),
            "heat_metric_type": "native",
            "native_metrics": {"push_count": 100, "raw_push": "爆"},
            "topics": ["ai"],
        },
        {
            "source_id": "ptt_soft_job",
            "source_name": "PTT Soft_Job",
            "published_at": (ref_now - datetime.timedelta(hours=6)).isoformat(),
            "heat_metric_type": "native",
            "native_metrics": {"push_count": 35, "raw_push": "35"},
            "topics": ["security"],
        },
        {
            "source_id": "ithome",
            "source_name": "iThome",
            "published_at": (ref_now - datetime.timedelta(hours=2)).isoformat(),
            "heat_metric_type": "cross_source",
            "mention_count": 2,
            "topics": ["privacy", "security"],
        },
        {
            "source_id": "cna_tech",
            "source_name": "中央社 CNA 科技",
            "published_at": (ref_now - datetime.timedelta(hours=5)).isoformat(),
            "heat_metric_type": "cross_source",
            "mention_count": 1,
            "topics": ["ai"],
        },
    ]

    labels = []
    for art in samples:
        score, label = compute_hot_score(art, reference_now=ref_now, lookback_hours=48)
        assert 0.0 <= score <= 100.0
        labels.append(label)

    assert labels[0] == "HN 245 pts / 82 msgs"
    assert labels[2] == "PTT 爆"
    assert labels[3] == "PTT 35 推"
    assert labels[4] == "2 個來源報導"
    assert labels[5] == "單一來源（新）"


# --- 5. Dual-Track AI: ENABLE_CARD_TRANSLATION Toggle, 7-Day Cache & 1-Call Daily Highlights ---


def test_card_translation_disabled_by_default_and_single_summary_call(tmp_path: Path) -> None:
    """When ENABLE_CARD_TRANSLATION=false, skip card translation API and call summary API exactly once."""
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    cache_path = tmp_path / "translation_cache.json"

    articles = [
        {
            "source_id": "bleepingcomputer",
            "source_name": "BleepingComputer",
            "region": "international",
            "source_type": "media",
            "title_orig": "Ransomware exploits zero-day vulnerability in VPN appliances",
            "summary_orig": "Active exploitation detected worldwide.",
            "url": "https://www.bleepingcomputer.com/news/vpn-0day",
            "published_at": ref_now.isoformat(),
            "topics": ["security"],
            "heat_metric_type": "cross_source",
            "mention_count": 2,
        },
        {
            "source_id": "openai_news",
            "source_name": "OpenAI News",
            "region": "international",
            "source_type": "media",
            "title_orig": "OpenAI introduces new AI safety evaluation suite for LLMs",
            "summary_orig": "Benchmarks cover prompt injection and model alignment.",
            "url": "https://openai.com/news/ai-safety-suite",
            "published_at": ref_now.isoformat(),
            "topics": ["ai"],
            "heat_metric_type": "cross_source",
            "mention_count": 1,
        },
    ]

    # Card translation disabled -> 0 POST calls even when api_key is present
    no_call_sess = FakeSession(
        post_handler=lambda u, kw: (_ for _ in ()).throw(AssertionError("Card translation should not call API"))
    )
    translated, t_stats = translate_articles(
        articles,
        enable_translation=False,
        api_key="fake-key",
        cache_path=cache_path,
        session=no_call_sess,
        reference_now=ref_now,
    )
    assert t_stats["enabled"] is False
    assert t_stats["api_batches_called"] == 0
    assert t_stats["skipped_disabled"] == 2
    assert len(no_call_sess.post_calls) == 0
    assert all(not a["is_translated"] for a in translated)
    assert translated[0]["title_zh"] == articles[0]["title_orig"]

    ranked = score_and_rank_articles(translated, reference_now=ref_now)

    # Daily highlights -> exactly 1 Gemini API call; empty 'privacy' category gets NO_ACTIVITY_MESSAGE
    summary_json = {
        "privacy": [NO_ACTIVITY_MESSAGE],
        "security": ["企業 VPN 裝置爆發零日漏洞遭勒索軟體利用。"],
        "ai": ["OpenAI 推出針對 LLM 提示詞注入的新一代 AI 安全評估工具。"],
    }
    summary_resp = {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps(summary_json, ensure_ascii=False)}]}}
        ]
    }
    sum_sess = FakeSession(post_handler=lambda u, kw: FakeResponse(json_data=summary_resp, status_code=200))
    highlights, s_stats = generate_daily_highlights(
        ranked,
        api_key="fake-key",
        model="gemini-2.5-flash",
        session=sum_sess,
        reference_now=ref_now,
    )
    assert len(sum_sess.post_calls) == 1
    assert s_stats["api_calls"] == 1
    assert s_stats["mode"] == "gemini"
    assert highlights["mode"] == "gemini"
    assert highlights["privacy"] == [NO_ACTIVITY_MESSAGE]
    assert "VPN" in highlights["security"][0]
    assert "OpenAI" in highlights["ai"][0]

    # Without GEMINI_API_KEY -> graceful fallback to Top-3 titles per topic, 0 API calls
    fb_highlights, fb_stats = generate_daily_highlights(
        ranked, api_key="", reference_now=ref_now
    )
    assert fb_stats["api_calls"] == 0
    assert fb_stats["mode"] == "fallback"
    assert fb_highlights["privacy"] == [NO_ACTIVITY_MESSAGE]
    assert len(fb_highlights["security"]) == 1
    assert "Ransomware" in fb_highlights["security"][0]


def test_translator_enabled_zh_skip_cache_hit_prune_and_no_api_key(tmp_path: Path) -> None:
    assert detect_title_language("台積電導入 AI 資安防護系統") == "zh"
    assert detect_title_language("CVE-2026-1234 嚴重漏洞修補") == "zh"
    assert detect_title_language("Critical Zero-Day Vulnerability Hits Cloud Routers") == "en"

    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    cache_path = tmp_path / "translation_cache.json"

    stale_cache = {
        "https://old.example.com/expired": {
            "title_zh": "過期標題",
            "summary_zh": "過期摘要",
            "original_lang": "en",
            "cached_at": (ref_now - datetime.timedelta(days=10)).isoformat(),
        }
    }
    cache_path.write_text(json.dumps(stale_cache, ensure_ascii=False), encoding="utf-8")

    articles = [
        {
            "source_id": "twcert_news",
            "source_name": "TWCERT/CC 資安新聞",
            "region": "taiwan",
            "source_type": "media",
            "title_orig": "TWCERT/CC 發布企業個資防護與漏洞修補建議",
            "summary_orig": "建議儘速更新修補程式。",
            "url": "https://www.twcert.org.tw/tw/cp-104-9999-1.html",
            "published_at": ref_now.isoformat(),
            "topics": ["privacy", "security"],
        },
        {
            "source_id": "bleepingcomputer",
            "source_name": "BleepingComputer",
            "region": "international",
            "source_type": "media",
            "title_orig": "New ransomware exploits CVE-2026-4444 in enterprise VPN",
            "summary_orig": "Attackers leverage a zero-day flaw to steal PII.",
            "url": "https://www.bleepingcomputer.com/news/vpn-flaw/?utm_source=rss",
            "published_at": ref_now.isoformat(),
            "topics": ["privacy", "security"],
        },
    ]

    # Enabled=True but missing GEMINI_API_KEY -> graceful fallback & expired cache pruned
    degraded, stats_no_key = translate_articles(
        articles,
        enable_translation=True,
        api_key="",
        cache_path=cache_path,
        reference_now=ref_now,
    )
    assert stats_no_key["api_key_configured"] is False
    assert stats_no_key["skipped_zh"] == 1
    assert stats_no_key["fallback_original"] == 1
    assert degraded[0]["is_translated"] is False
    assert degraded[0]["original_lang"] == "zh"
    assert degraded[1]["is_translated"] is False
    assert load_and_prune_cache(cache_path, reference_now=ref_now) == {}

    # Enabled=True with API key -> translates foreign article & writes 7-day cache
    gemini_resp = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                [
                                    {
                                        "id": 0,
                                        "title_zh": "新型勒索軟體利用企業 VPN 的 CVE-2026-4444 漏洞發動攻擊",
                                        "summary_zh": "攻擊者利用 Zero-day 漏洞竊取個資。",
                                    }
                                ],
                                ensure_ascii=False,
                            )
                        }
                    ]
                }
            }
        ]
    }
    mock_sess = FakeSession(post_handler=lambda u, kw: FakeResponse(json_data=gemini_resp, status_code=200))
    first_out, stats1 = translate_articles(
        articles,
        enable_translation=True,
        api_key="fake-test-key",
        model="gemini-2.5-flash",
        cache_path=cache_path,
        session=mock_sess,
        reference_now=ref_now,
    )
    assert len(mock_sess.post_calls) == 1
    assert "gemini-2.5-flash:generateContent" in mock_sess.post_calls[0]["url"]
    assert stats1["skipped_zh"] == 1
    assert stats1["api_translated"] == 1
    assert first_out[1]["is_translated"] is True
    assert first_out[1]["title_zh"].startswith("新型勒索軟體")

    # Second run hits 7-day cache -> ZERO API calls
    second_sess = FakeSession(
        post_handler=lambda u, kw: (_ for _ in ()).throw(AssertionError("API should not be called on cache hit"))
    )
    second_out, stats2 = translate_articles(
        articles,
        enable_translation=True,
        api_key="fake-test-key",
        model="gemini-2.5-flash",
        cache_path=cache_path,
        session=second_sess,
        reference_now=ref_now + datetime.timedelta(hours=6),
    )
    assert len(second_sess.post_calls) == 0
    assert stats2["cache_hits"] == 1
    assert second_out[1]["is_translated"] is True
    assert second_out[1]["title_zh"] == first_out[1]["title_zh"]


# --- 6. Dashboard HTML (Zero CDN, Highlights, Thumbnails, Sandbox JS) & Workflow YAML ---


def test_dashboard_generation_highlights_thumbnails_js_and_workflow_yaml(tmp_path: Path) -> None:
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    ranked = score_and_rank_articles(
        [
            {
                "source_id": "bleepingcomputer",
                "source_name": "BleepingComputer",
                "region": "international",
                "source_type": "media",
                "title_orig": "Critical AI Zero-Day Vulnerability Disclosed",
                "title_zh": "重大 AI 零日漏洞曝光",
                "summary_orig": "Researchers found a critical flaw.",
                "summary_zh": "研究人員發現重大漏洞。",
                "image_url": "https://cdn.example.com/hero.jpg",
                "is_translated": True,
                "original_lang": "en",
                "url": "https://www.bleepingcomputer.com/news/test",
                "published_at": (ref_now - datetime.timedelta(hours=2)).isoformat(),
                "topics": ["security", "ai"],
                "heat_metric_type": "cross_source",
                "mention_count": 2,
                "mentioned_sources": ["BleepingComputer", "The Hacker News"],
            },
            {
                "source_id": "twcert_news",
                "source_name": "TWCERT/CC 資安新聞",
                "region": "taiwan",
                "source_type": "media",
                "title_orig": "TWCERT/CC 公告個資防護提醒",
                "title_zh": "TWCERT/CC 公告個資防護提醒",
                "summary_orig": "提醒企業強化存取權限。",
                "summary_zh": "提醒企業強化存取權限。",
                "image_url": None,
                "is_translated": False,
                "original_lang": "zh",
                "url": "https://www.twcert.org.tw/tw/cp-104-1234-1.html",
                "published_at": (ref_now - datetime.timedelta(hours=1)).isoformat(),
                "topics": ["privacy"],
                "heat_metric_type": "cross_source",
                "mention_count": 1,
                "mentioned_sources": ["TWCERT/CC 資安新聞"],
            },
        ],
        reference_now=ref_now,
    )
    statuses = [
        {"id": "bleepingcomputer", "name": "BleepingComputer", "region": "international", "source_type": "media", "enabled": True, "status": "ok", "count": 1, "fallback_used": False, "message": ""},
        {"id": "dcard_gnews", "name": "Dcard", "region": "taiwan", "source_type": "community", "enabled": True, "status": "ok_empty", "count": 0, "fallback_used": False, "message": ""},
        {"id": "dcard_direct", "name": "Dcard (直連 API)", "region": "taiwan", "source_type": "community", "enabled": False, "status": "disabled", "count": 0, "fallback_used": False, "message": "Cloudflare blocked"},
    ]
    highlights = {
        "mode": "gemini",
        "model": "gemini-2.5-flash",
        "generated_at": ref_now.isoformat(),
        "note": "由 gemini-2.5-flash 自動彙整",
        "privacy": ["TWCERT/CC 提醒台灣企業檢視個資權限設定。"],
        "security": ["重大 AI 系統零日漏洞曝光，多間媒體同步報導。"],
        "ai": ["AI 安全與零日防護成為本日焦點。"],
    }

    paths = build_outputs(
        articles=ranked,
        source_statuses=statuses,
        translation_stats={"enabled": True, "model": "gemini-2.5-flash", "api_key_configured": True},
        daily_highlights=highlights,
        summary_stats={"mode": "gemini", "api_calls": 1},
        reference_now=ref_now,
        data_dir=tmp_path / "data",
        reports_dir=tmp_path / "reports",
        docs_dir=tmp_path / "docs",
    )

    assert paths["daily_json"].name == "2026-12-31.json"
    latest_data = json.loads(paths["latest_json"].read_text(encoding="utf-8"))
    assert latest_data["stats"]["successful_sources_total"] == 2
    assert latest_data["stats"]["enabled_sources_total"] == 2
    assert latest_data["daily_highlights"]["privacy"] == highlights["privacy"]

    report_md = paths["report_md"].read_text(encoding="utf-8")
    assert "## 今日重點摘要" in report_md
    assert "### 個資（Privacy）" in report_md
    assert "## 個資 Top 10" in report_md
    assert "## 資安 Top 10" in report_md
    assert "## AI Top 10" in report_md
    assert "原文標題：Critical AI Zero-Day Vulnerability Disclosed" in report_md

    html = paths["dashboard_html"].read_text(encoding="utf-8")
    # Zero external CDN check
    assert not re.search(r'<script[^>]+src=["\']https?://', html, re.IGNORECASE)
    assert not re.search(r'<link[^>]+href=["\']https?://', html, re.IGNORECASE)
    assert "safeStorageGet" in html
    assert "safeStorageSet" in html
    assert "點擊標題開啟原文，如需閱讀完整中文內容可直接使用瀏覽器翻譯功能" in html
    assert 'loading="lazy"' in html
    assert 'referrerpolicy="no-referrer"' in html
    assert "this.style.display=\\'none\\'" in html
    assert 'target="_blank" rel="noopener noreferrer"' in html

    # Node.js syntax check on inline JS
    script_matches = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
    assert len(script_matches) == 1
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=True) as tmp_js:
        tmp_js.write(script_matches[0])
        tmp_js.flush()
        proc = subprocess.run(["node", "--check", tmp_js.name], capture_output=True, text=True)
        assert proc.returncode == 0, f"JS syntax error: {proc.stderr}"

    # Verify GitHub Actions workflow YAML parses cleanly and passes ENABLE_CARD_TRANSLATION
    workflow_path = BASE_DIR / ".github" / "workflows" / "daily_radar.yml"
    wf_data = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    assert isinstance(wf_data, dict)
    on_block = wf_data.get("on", wf_data.get(True))
    assert on_block["schedule"][0]["cron"] == "30 0 * * *"
    assert "workflow_dispatch" in on_block
    run_steps = wf_data["jobs"]["run-radar"]["steps"]
    radar_step = [s for s in run_steps if s.get("run") == "python run_radar.py"][0]
    assert "GEMINI_API_KEY" in radar_step["env"]
    assert "GEMINI_MODEL" in radar_step["env"]
    assert "ENABLE_CARD_TRANSLATION" in radar_step["env"]


def test_single_source_crash_and_summary_or_batch_failure_graceful_degradation(tmp_path: Path) -> None:
    """Verify graceful degradation when a source fails, a translation batch fails, and summary API fails."""
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)

    good_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Good Feed</title>
      <item>
        <title>Critical ransomware zero-day vulnerability hits cloud servers</title>
        <link>https://good.example.com/1</link>
        <pubDate>Thu, 31 Dec 2026 03:00:00 GMT</pubDate>
      </item>
      <item>
        <title>OpenAI launches new AI safety benchmark for LLM evaluation</title>
        <link>https://good.example.com/2</link>
        <pubDate>Thu, 31 Dec 2026 04:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    def get_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if "broken.example.com" in url:
            raise ConnectionError("Simulated timeout / DNS failure")
        return FakeResponse(text=good_rss, status_code=200)

    bad_src = SourceConfig(
        id="broken_src",
        name="Broken Source",
        region="international",
        source_type="media",
        fetch_type="rss",
        url="https://broken.example.com/rss.xml",
    )
    good_src = SourceConfig(
        id="good_src",
        name="Good Source",
        region="international",
        source_type="media",
        fetch_type="rss",
        url="https://good.example.com/rss.xml",
    )

    sess = FakeSession(get_handler=get_handler)
    st_bad, items_bad = collect_source(bad_src, session=sess, reference_now=ref_now)
    st_good, items_good = collect_source(good_src, session=sess, reference_now=ref_now)
    assert st_bad["status"] == "fail"
    assert items_bad == []
    assert st_good["status"] == "ok"

    filtered = filter_and_classify(items_good, reference_now=ref_now)
    deduped = deduplicate_articles(filtered)

    # First translation batch succeeds, second batch fails (HTTP 500)
    call_counter = {"n": 0}

    def post_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        call_counter["n"] += 1
        if call_counter["n"] == 1:
            return FakeResponse(
                json_data={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            [{"id": 0, "title_zh": "重大勒索軟體零日漏洞波及雲端伺服器", "summary_zh": ""}],
                                            ensure_ascii=False,
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
                status_code=200,
            )
        return FakeResponse(text="Internal Server Error", status_code=500)

    trans_sess = FakeSession(post_handler=post_handler)
    translated, t_stats = translate_articles(
        deduped,
        enable_translation=True,
        api_key="fake-key",
        batch_size=1,
        cache_path=tmp_path / "cache.json",
        session=trans_sess,
        reference_now=ref_now,
    )
    assert t_stats["api_batches_called"] == 2
    assert t_stats["api_batches_failed"] == 1
    assert t_stats["api_translated"] == 1
    assert translated[0]["is_translated"] is True
    assert translated[1]["is_translated"] is False

    ranked = score_and_rank_articles(translated, reference_now=ref_now)

    # Summary API failure -> gracefully falls back to Top-3 titles without throwing
    failing_sum_sess = FakeSession(post_handler=lambda u, kw: FakeResponse(text="503", status_code=503))
    hl, s_stats = generate_daily_highlights(
        ranked, api_key="fake-key", session=failing_sum_sess, reference_now=ref_now
    )
    assert s_stats["mode"] == "fallback"
    assert hl["mode"] == "fallback"
    assert hl["privacy"] == [NO_ACTIVITY_MESSAGE]
    assert len(hl["security"]) == 1


def test_dashboard_sandbox_js_with_broken_localstorage_and_missing_highlights(tmp_path: Path) -> None:
    """Verify JS renders cleanly under throwing localStorage, renders thumbnails with onerror, and hides missing highlights."""
    ref_now = datetime.datetime(2026, 12, 31, 13, 0, tzinfo=TZ_UTC8)
    ranked = score_and_rank_articles(
        [
            {
                "source_id": "ithome",
                "source_name": "iThome",
                "region": "taiwan",
                "source_type": "media",
                "title_orig": "iThome：台灣 AI 資安與個資法規實務",
                "title_zh": "iThome：台灣 AI 資安與個資法規實務",
                "summary_orig": "摘要內容",
                "summary_zh": "摘要內容",
                "image_url": "https://cdn.example.com/thumb.png",
                "is_translated": False,
                "original_lang": "zh",
                "url": "https://www.ithome.com.tw/news/999",
                "published_at": ref_now.isoformat(),
                "topics": ["privacy", "security", "ai"],
                "heat_metric_type": "cross_source",
                "mention_count": 1,
                "mentioned_sources": ["iThome"],
            }
        ],
        reference_now=ref_now,
    )
    # Intentionally omit daily_highlights (simulating legacy snapshot)
    paths = build_outputs(
        articles=ranked,
        source_statuses=[
            {"id": "ithome", "name": "iThome", "region": "taiwan", "source_type": "media", "enabled": True, "status": "ok", "count": 1, "fallback_used": False, "message": ""}
        ],
        translation_stats={"enabled": False, "model": "gemini-2.5-flash", "api_key_configured": False},
        daily_highlights=None,
        reference_now=ref_now,
        data_dir=tmp_path / "data",
        reports_dir=tmp_path / "reports",
        docs_dir=tmp_path / "docs",
    )
    html = paths["dashboard_html"].read_text(encoding="utf-8")
    data_match = re.search(
        r'<script id="radar-data" type="application/json">(.*?)</script>', html, flags=re.DOTALL
    )
    js_match = re.search(r"<script>(.*?)</script>", html, flags=re.DOTALL)
    assert data_match and js_match

    harness = f"""
    const elements = {{}};
    function makeEl(id) {{
      return {{
        id,
        innerHTML: "",
        textContent: id === "radar-data" ? {json.dumps(data_match.group(1))} : "",
        value: "",
        style: {{ display: "" }},
        attrs: {{}},
        setAttribute(k, v) {{ this.attrs[k] = v; }},
        getAttribute(k) {{ return this.attrs[k] || null; }},
        addEventListener() {{}},
        querySelectorAll() {{ return []; }}
      }};
    }}
    global.window = {{
      get localStorage() {{ throw new Error("SecurityError: sandboxed iframe"); }},
      matchMedia() {{ throw new Error("blocked"); }}
    }};
    global.document = {{
      documentElement: makeEl("html"),
      getElementById(id) {{
        if (!elements[id]) elements[id] = makeEl(id);
        return elements[id];
      }}
    }};
    {js_match.group(1)}
    if (elements["highlights-section"].style.display !== "none") {{
      throw new Error("Highlights section should stay hidden when daily_highlights is null");
    }}
    if (!elements["article-list"].innerHTML.includes('onerror="this.style.display=\\'none\\'"')) {{
      throw new Error("Thumbnail img missing onerror fallback");
    }}
    if (!elements["article-list"].innerHTML.includes("iThome：台灣 AI 資安與個資法規實務")) {{
      throw new Error("Dashboard failed to render article list");
    }}
    if (!elements["trend-notice"].textContent.includes("累積 2 天以上資料後將顯示完整趨勢線")) {{
      throw new Error("1-day trend notice missing: " + elements["trend-notice"].textContent);
    }}
    if (!elements["trend-svg"].innerHTML.includes("trend-dot-privacy")) {{
      throw new Error("1-day single-point circle missing from SVG");
    }}
    console.log("SANDBOX_OK");
    """
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
    assert proc.returncode == 0, f"Sandbox JS error: {proc.stderr}"
    assert "SANDBOX_OK" in proc.stdout


def test_trend_history_idempotency_and_7day_svg_chart(tmp_path: Path) -> None:
    """Simulate 7 days in trend_history.csv, verify same-day idempotency, zero CDN, and SVG chart lines."""
    data_dir = tmp_path / "data"
    reports_dir = tmp_path / "reports"
    docs_dir = tmp_path / "docs"
    csv_path = data_dir / "trend_history.csv"

    # Seed 6 prior days of historical volume data
    base_day = datetime.date(2026, 12, 25)
    for offset in range(6):
        day_str = (base_day + datetime.timedelta(days=offset)).isoformat()
        update_trend_history(
            date_str=day_str,
            total_count=90 + offset * 8,
            privacy_count=12 + offset * 2,
            security_count=35 + offset * 3,
            ai_count=55 + offset * 4,
            sources_ok_count=33,
            sources_total_count=36,
            csv_path=csv_path,
        )

    assert len(load_trend_history(csv_path)) == 6

    # Day 7 (2026-12-31) first run
    ref_now = datetime.datetime(2026, 12, 31, 8, 5, tzinfo=TZ_UTC8)
    sample_articles_v1 = [
        {
            "source_id": "ithome",
            "source_name": "iThome",
            "region": "taiwan",
            "source_type": "media",
            "title_orig": "個資外洩通報",
            "title_zh": "個資外洩通報",
            "summary_orig": "摘要",
            "summary_zh": "摘要",
            "image_url": None,
            "is_translated": False,
            "original_lang": "zh",
            "url": "https://www.ithome.com.tw/news/1",
            "published_at": ref_now.isoformat(),
            "topics": ["privacy", "security"],
            "heat_metric_type": "cross_source",
            "mention_count": 1,
            "mentioned_sources": ["iThome"],
            "hot_score": 60.0,
            "heat_label": "單一來源（新）",
        }
    ]
    statuses = [
        {"id": "ithome", "name": "iThome", "region": "taiwan", "source_type": "media", "enabled": True, "status": "ok", "count": 1, "fallback_used": False, "message": ""},
        {"id": "dcard_gnews", "name": "Dcard", "region": "taiwan", "source_type": "community", "enabled": True, "status": "ok_empty", "count": 0, "fallback_used": False, "message": ""},
    ]

    build_outputs(
        articles=sample_articles_v1,
        source_statuses=statuses,
        translation_stats={"enabled": False, "model": "gemini-2.5-flash", "api_key_configured": False},
        reference_now=ref_now,
        data_dir=data_dir,
        reports_dir=reports_dir,
        docs_dir=docs_dir,
    )
    rows_after_run1 = load_trend_history(csv_path)
    assert len(rows_after_run1) == 7
    assert rows_after_run1[-1]["date"] == "2026-12-31"
    assert rows_after_run1[-1]["total_count"] == 1

    # Re-run SAME day (2026-12-31) with 2 articles -> must overwrite day 7 row in-place (still 7 rows!)
    sample_articles_v2 = sample_articles_v1 + [
        {
            "source_id": "technews",
            "source_name": "科技新報 TechNews",
            "region": "taiwan",
            "source_type": "media",
            "title_orig": "AI 模型新突破",
            "title_zh": "AI 模型新突破",
            "summary_orig": "AI 摘要",
            "summary_zh": "AI 摘要",
            "image_url": None,
            "is_translated": False,
            "original_lang": "zh",
            "url": "https://technews.tw/2026/12/31/ai-news/",
            "published_at": ref_now.isoformat(),
            "topics": ["ai"],
            "heat_metric_type": "cross_source",
            "mention_count": 1,
            "mentioned_sources": ["科技新報 TechNews"],
            "hot_score": 58.0,
            "heat_label": "單一來源（新）",
        }
    ]
    paths = build_outputs(
        articles=sample_articles_v2,
        source_statuses=statuses,
        translation_stats={"enabled": False, "model": "gemini-2.5-flash", "api_key_configured": False},
        reference_now=ref_now,
        data_dir=data_dir,
        reports_dir=reports_dir,
        docs_dir=docs_dir,
    )

    csv_lines = csv_path.read_text(encoding="utf-8").strip().splitlines()
    assert csv_lines[0] == ",".join(TREND_CSV_COLUMNS)
    assert len(csv_lines) == 8  # 1 header + 7 unique dates (no duplicate!)
    rows_after_run2 = load_trend_history(csv_path)
    assert len(rows_after_run2) == 7
    assert rows_after_run2[0]["date"] == "2026-12-25"  # Prior history preserved
    assert rows_after_run2[-1]["date"] == "2026-12-31"
    assert rows_after_run2[-1]["total_count"] == 2
    assert rows_after_run2[-1]["ai_count"] == 1
    assert rows_after_run2[-1]["sources_ok_count"] == 2
    assert rows_after_run2[-1]["sources_total_count"] == 2

    # Verify zero external CDN and inline SVG polyline rendering in Node.js
    html = paths["dashboard_html"].read_text(encoding="utf-8")
    assert not re.search(r'<script[^>]+src=["\']https?://', html, re.IGNORECASE)
    assert not re.search(r'<link[^>]+href=["\']https?://', html, re.IGNORECASE)

    data_match = re.search(
        r'<script id="radar-data" type="application/json">(.*?)</script>', html, flags=re.DOTALL
    )
    js_match = re.search(r"<script>(.*?)</script>", html, flags=re.DOTALL)
    assert data_match and js_match

    harness = f"""
    const elements = {{}};
    function makeEl(id) {{
      return {{
        id,
        innerHTML: "",
        textContent: id === "radar-data" ? {json.dumps(data_match.group(1))} : "",
        value: "",
        style: {{ display: "" }},
        attrs: {{}},
        setAttribute(k, v) {{ this.attrs[k] = v; }},
        getAttribute(k) {{ return this.attrs[k] || null; }},
        addEventListener() {{}},
        querySelectorAll() {{ return []; }}
      }};
    }}
    global.window = {{
      localStorage: {{ getItem() {{ return null; }}, setItem() {{}} }},
      matchMedia() {{ return {{ matches: false }}; }}
    }};
    global.document = {{
      documentElement: makeEl("html"),
      getElementById(id) {{
        if (!elements[id]) elements[id] = makeEl(id);
        return elements[id];
      }}
    }};
    {js_match.group(1)}
    const svgHtml = elements["trend-svg"].innerHTML;
    for (const cls of ["trend-line-privacy", "trend-line-security", "trend-line-ai", "trend-line-total"]) {{
      if (!svgHtml.includes(cls)) {{
        throw new Error("Missing SVG polyline class: " + cls);
      }}
    }}
    const hitCount = (svgHtml.match(/class="trend-hit"/g) || []).length;
    if (hitCount !== 7) {{
      throw new Error("Expected 7 interactive hover columns, got " + hitCount);
    }}
    if (!elements["trend-notice"].textContent.includes("共 7 天")) {{
      throw new Error("Unexpected 7-day notice: " + elements["trend-notice"].textContent);
    }}
    console.log("SVG_7DAY_OK");
    """
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
    assert proc.returncode == 0, f"7-day SVG JS error: {proc.stderr}"
    assert "SVG_7DAY_OK" in proc.stdout

    # Confirm workflow commits data/ (which includes data/trend_history.csv)
    workflow_text = (BASE_DIR / ".github" / "workflows" / "daily_radar.yml").read_text(encoding="utf-8")
    assert "git add data/ reports/ docs/" in workflow_text


def test_gemini_client_falls_back_to_vertex_express_on_401() -> None:
    """Verify 401 on AI Studio automatically retries Vertex AI Express and caches working surface."""
    from gemini_client import VERTEX_EXPRESS_API_BASE, call_gemini_json, reset_resolved_base

    reset_resolved_base()
    try:
        def post_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
            if "generativelanguage.googleapis.com" in url:
                return FakeResponse(
                    json_data={
                        "error": {
                            "code": 401,
                            "message": "API key not valid.",
                            "status": "UNAUTHENTICATED",
                            "details": [{"reason": "ACCESS_TOKEN_TYPE_UNSUPPORTED"}],
                        }
                    },
                    status_code=401,
                )
            assert url.startswith(VERTEX_EXPRESS_API_BASE)
            return FakeResponse(
                json_data={
                    "candidates": [
                        {"content": {"parts": [{"text": '{"ok": true}'}]}}
                    ]
                },
                status_code=200,
            )

        sess = FakeSession(post_handler=post_handler)
        result = call_gemini_json("hello", api_key="AQ.fake-key", model="gemini-2.5-flash", session=sess)
        assert result == {"ok": True}
        assert len(sess.post_calls) == 2

        # Second call reuses cached Vertex Express endpoint directly (only 1 POST)
        result2 = call_gemini_json("hello2", api_key="AQ.fake-key", model="gemini-2.5-flash", session=sess)
        assert result2 == {"ok": True}
        assert len(sess.post_calls) == 3
    finally:
        reset_resolved_base()


