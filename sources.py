"""Extensible source definitions and URL builders for Daily Tech Radar."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus


GOOGLE_NEWS_RSS_BASE = "https://news.google.com/rss/search"
HN_ALGOLIA_ENDPOINT = "https://hn.algolia.com/api/v1/search_by_date"


def build_google_news_rss_url(
    query: str,
    hl: str = "zh-TW",
    gl: str = "TW",
    ceid: str = "TW:zh-Hant",
) -> str:
    """Build a Google News RSS URL with mandatory quote_plus encoding for query params."""
    encoded_q = quote_plus(query)
    return f"{GOOGLE_NEWS_RSS_BASE}?q={encoded_q}&hl={quote_plus(hl)}&gl={quote_plus(gl)}&ceid={ceid}"


def build_hn_algolia_url(
    query: str,
    cutoff_timestamp: int,
    hits_per_page: int = 50,
) -> str:
    """Build an HTTPS Hacker News Algolia search_by_date URL with exact required params."""
    encoded_q = quote_plus(query)
    numeric_filter = quote_plus(f"created_at_i>{int(cutoff_timestamp)}")
    return (
        f"{HN_ALGOLIA_ENDPOINT}"
        f"?query={encoded_q}"
        f"&tags=story"
        f"&hitsPerPage={int(hits_per_page)}"
        f"&numericFilters={numeric_filter}"
    )


@dataclass(frozen=True)
class SourceConfig:
    """Configuration schema for an extensible news or community source."""

    id: str
    name: str
    region: str  # "taiwan" | "international"
    source_type: str  # "media" | "community"
    fetch_type: str  # "rss" | "google_news_rss" | "infosec_tw" | "ptt" | "hn_algolia" | "dcard_direct"
    url: str = ""
    enabled: bool = True
    fallback_url: str = ""
    query: str = ""
    queries: tuple[str, ...] = field(default_factory=tuple)
    board: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    disabled_reason: str = ""


def get_sources() -> list[SourceConfig]:
    """Return all configured sources (Taiwan local, international RSS, and global communities)."""
    return [
        # --- 1. 台灣在地論壇與資安／科技媒體 ---
        SourceConfig(
            id="infosec_tw",
            name="資安人",
            region="taiwan",
            source_type="media",
            fetch_type="infosec_tw",
            url="https://www.informationsecurity.com.tw/rss/",
            fallback_url=build_google_news_rss_url("site:informationsecurity.com.tw"),
            extra={
                "web_url": "https://www.informationsecurity.com.tw/article/article_list.aspx",
                "rss_candidates": [
                    "https://www.informationsecurity.com.tw/rss/",
                    "https://www.informationsecurity.com.tw/rss/rss.xml",
                ],
            },
            enabled=True,
        ),
        SourceConfig(
            id="twcert_news",
            name="TWCERT/CC 資安新聞",
            region="taiwan",
            source_type="media",
            fetch_type="rss",
            url="https://www.twcert.org.tw/tw/rss-104-1.xml",
            fallback_url=build_google_news_rss_url("site:twcert.org.tw"),
            enabled=True,
        ),
        SourceConfig(
            id="twcert_tvn",
            name="TWCERT/CC 漏洞公告",
            region="taiwan",
            source_type="media",
            fetch_type="rss",
            url="https://www.twcert.org.tw/tw/rss-132-1.xml",
            enabled=True,
        ),
        SourceConfig(
            id="ptt_tech_job",
            name="PTT Tech_Job",
            region="taiwan",
            source_type="community",
            fetch_type="ptt",
            url="https://www.ptt.cc/bbs/Tech_Job/index.html",
            board="Tech_Job",
            extra={"min_articles": 15, "max_extra_pages": 1},
            enabled=True,
        ),
        SourceConfig(
            id="ptt_soft_job",
            name="PTT Soft_Job",
            region="taiwan",
            source_type="community",
            fetch_type="ptt",
            url="https://www.ptt.cc/bbs/Soft_Job/index.html",
            board="Soft_Job",
            extra={"min_articles": 15, "max_extra_pages": 1},
            enabled=True,
        ),
        SourceConfig(
            id="ptt_ai_art",
            name="PTT AI_Art",
            region="taiwan",
            source_type="community",
            fetch_type="ptt",
            url="https://www.ptt.cc/bbs/AI_Art/index.html",
            board="AI_Art",
            extra={"min_articles": 15, "max_extra_pages": 1},
            enabled=True,
        ),
        SourceConfig(
            id="mobile01_gnews",
            name="Mobile01",
            region="taiwan",
            source_type="community",
            fetch_type="google_news_rss",
            query="site:mobile01.com (資安 OR 個資 OR AI)",
            url=build_google_news_rss_url("site:mobile01.com (資安 OR 個資 OR AI)"),
            enabled=True,
        ),
        SourceConfig(
            id="dcard_gnews",
            name="Dcard",
            region="taiwan",
            source_type="community",
            fetch_type="google_news_rss",
            query="site:dcard.tw (資安 OR 個資 OR AI)",
            url=build_google_news_rss_url("site:dcard.tw (資安 OR 個資 OR AI)"),
            enabled=True,
        ),
        # 保留 Dcard 直連設定供日後切換，但因 Cloudflare 對雲端機房 IP 嚴格阻擋預設停用
        SourceConfig(
            id="dcard_direct",
            name="Dcard (直連 API)",
            region="taiwan",
            source_type="community",
            fetch_type="dcard_direct",
            url="https://www.dcard.tw/service/api/v2/posts?popular=true&limit=30",
            enabled=False,
            disabled_reason=(
                "Cloudflare 對雲端機房與 GitHub Actions IP 阻擋嚴格，"
                "易回傳 403 或假 HTTP 200 驗證頁，故預設關閉並改以 Google News RSS 為主管道。"
            ),
        ),
        SourceConfig(
            id="ithome",
            name="iThome",
            region="taiwan",
            source_type="media",
            fetch_type="rss",
            url="https://www.ithome.com.tw/rss.xml",
            enabled=True,
        ),
        SourceConfig(
            id="cna_tech",
            name="中央社 CNA 科技",
            region="taiwan",
            source_type="media",
            fetch_type="rss",
            url="https://feeds.feedburner.com/rsscna/technology",
            enabled=True,
        ),
        SourceConfig(
            id="ltn_all",
            name="自由時報即時新聞",
            region="taiwan",
            source_type="media",
            fetch_type="rss",
            url="https://news.ltn.com.tw/rss/all.xml",
            enabled=True,
        ),
        SourceConfig(
            id="technews",
            name="科技新報 TechNews",
            region="taiwan",
            source_type="media",
            fetch_type="rss",
            url="https://technews.tw/feed/",
            fallback_url=build_google_news_rss_url("site:technews.tw (資安 OR 個資 OR AI)"),
            enabled=True,
        ),
        SourceConfig(
            id="bnext_gnews",
            name="數位時代 BusinessNext",
            region="taiwan",
            source_type="media",
            fetch_type="google_news_rss",
            query="site:bnext.com.tw (資安 OR 個資 OR AI)",
            url=build_google_news_rss_url("site:bnext.com.tw (資安 OR 個資 OR AI)"),
            enabled=True,
        ),
        # --- 2. 國際資安權威媒體（全數預設啟用） ---
        SourceConfig(
            id="bleepingcomputer",
            name="BleepingComputer",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.bleepingcomputer.com/feed/",
            fallback_url=build_google_news_rss_url(
                "site:bleepingcomputer.com",
                hl="en-US",
                gl="US",
                ceid="US:en",
            ),
            enabled=True,
        ),
        SourceConfig(
            id="the_hacker_news",
            name="The Hacker News",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://feeds.feedburner.com/TheHackersNews",
            enabled=True,
        ),
        SourceConfig(
            id="cisa_news",
            name="CISA News",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.cisa.gov/news.xml",
            enabled=True,
        ),
        SourceConfig(
            id="krebs_on_security",
            name="Krebs on Security",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://krebsonsecurity.com/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="the_record",
            name="The Record",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://therecord.media/feed",
            enabled=True,
        ),
        SourceConfig(
            id="hackread",
            name="Hackread",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.hackread.com/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="dark_reading",
            name="Dark Reading",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.darkreading.com/rss.xml",
            enabled=True,
        ),
        SourceConfig(
            id="securityweek",
            name="SecurityWeek",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.securityweek.com/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="unit42",
            name="Unit 42 (Palo Alto Networks)",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://unit42.paloaltonetworks.com/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="microsoft_security_blog",
            name="Microsoft Security Blog",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.microsoft.com/en-us/security/blog/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="google_project_zero",
            name="Google Project Zero",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://googleprojectzero.blogspot.com/feeds/posts/default",
            enabled=True,
        ),
        SourceConfig(
            id="sans_isc",
            name="SANS ISC",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://isc.sans.edu/rssfeed.xml",
            enabled=True,
        ),
        SourceConfig(
            id="cso_online",
            name="CSO Online",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.csoonline.com/feed/",
            enabled=True,
        ),
        # --- 3. 國際 AI 與科技媒體（預設啟用，arXiv 維持關閉） ---
        SourceConfig(
            id="openai_news",
            name="OpenAI News",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://openai.com/news/rss.xml",
            enabled=True,
        ),
        SourceConfig(
            id="google_deepmind",
            name="Google DeepMind",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://deepmind.google/blog/rss.xml",
            enabled=True,
        ),
        SourceConfig(
            id="google_ai_blog",
            name="Google AI Blog",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://blog.google/innovation-and-ai/technology/ai/rss/",
            enabled=True,
        ),
        SourceConfig(
            id="huggingface_blog",
            name="Hugging Face Blog",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://huggingface.co/blog/feed.xml",
            enabled=True,
        ),
        SourceConfig(
            id="the_verge_ai",
            name="The Verge AI",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
            enabled=True,
        ),
        SourceConfig(
            id="mit_tech_review_ai",
            name="MIT Technology Review AI",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.technologyreview.com/topic/artificial-intelligence/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="techcrunch_ai",
            name="TechCrunch AI",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://techcrunch.com/category/artificial-intelligence/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="ars_technica_ai",
            name="Ars Technica AI",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://arstechnica.com/ai/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="marktechpost",
            name="MarkTechPost",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://www.marktechpost.com/feed/",
            enabled=True,
        ),
        SourceConfig(
            id="arxiv_cs_ai",
            name="arXiv cs.AI",
            region="international",
            source_type="media",
            fetch_type="rss",
            url="https://rss.arxiv.org/rss/cs.AI",
            enabled=False,
            disabled_reason="平日論文量極大，易淹沒新聞版面，保留於設定檔供按需開啟。",
        ),
        # --- 4. 全球技術社群（Hacker News Algolia API） ---
        SourceConfig(
            id="hacker_news",
            name="Hacker News",
            region="international",
            source_type="community",
            fetch_type="hn_algolia",
            url=HN_ALGOLIA_ENDPOINT,
            queries=("privacy", "cybersecurity", "data breach", "AI", "LLM"),
            extra={"hits_per_page": 50},
            enabled=True,
        ),
    ]
