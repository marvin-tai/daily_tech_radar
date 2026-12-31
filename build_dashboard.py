"""Output generator: daily JSON snapshots, trend CSV, Markdown report, and zero-CDN SVG dashboard."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

from config import (
    DATA_DIR,
    DOCS_DIR,
    REPORTS_DIR,
    TOPIC_META,
    TZ_UTC8,
    ensure_output_dirs,
    now_utc8,
)
from processor import load_trend_history, update_trend_history


def _format_utc8_display(iso_str: str) -> str:
    try:
        dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ_UTC8)
        dt = dt.astimezone(TZ_UTC8)
        return dt.strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, AttributeError):
        return str(iso_str or "")


def compute_summary_stats(
    articles: list[dict[str, Any]],
    source_statuses: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute KPI counters including ok + ok_empty successful source totals."""
    enabled_sources = [s for s in source_statuses if s.get("enabled", True)]
    successful_sources = [
        s for s in enabled_sources if s.get("status") in ("ok", "ok_empty")
    ]
    failed_sources = [s for s in enabled_sources if s.get("status") == "fail"]
    empty_sources = [s for s in enabled_sources if s.get("status") == "ok_empty"]

    topic_counts = {
        "privacy": sum(1 for a in articles if "privacy" in (a.get("topics") or [])),
        "security": sum(1 for a in articles if "security" in (a.get("topics") or [])),
        "ai": sum(1 for a in articles if "ai" in (a.get("topics") or [])),
    }

    return {
        "total_articles": len(articles),
        "topic_counts": topic_counts,
        "taiwan_count": sum(1 for a in articles if a.get("region") == "taiwan"),
        "international_count": sum(1 for a in articles if a.get("region") == "international"),
        "translated_count": sum(1 for a in articles if a.get("is_translated")),
        "with_image_count": sum(1 for a in articles if a.get("image_url")),
        "enabled_sources_total": len(enabled_sources),
        "successful_sources_total": len(successful_sources),
        "empty_sources_total": len(empty_sources),
        "failed_sources_total": len(failed_sources),
    }


def build_payload(
    articles: list[dict[str, Any]],
    source_statuses: list[dict[str, Any]],
    translation_stats: dict[str, Any],
    daily_highlights: dict[str, Any] | None = None,
    summary_stats: dict[str, Any] | None = None,
    trend_history: list[dict[str, Any]] | None = None,
    reference_now: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Build the unified JSON payload saved to data/latest.json and data/YYYY-MM-DD.json."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    stats = compute_summary_stats(articles, source_statuses)
    return {
        "generated_at": ref.isoformat(),
        "date": ref.strftime("%Y-%m-%d"),
        "timezone": "UTC+8",
        "stats": stats,
        "translation_stats": translation_stats,
        "summary_stats": summary_stats or {},
        "daily_highlights": daily_highlights,
        "trend_history": trend_history if trend_history is not None else [],
        "sources": source_statuses,
        "articles": articles,
    }


def render_markdown_report(payload: dict[str, Any], top_n: int = 10) -> str:
    """Render reports/latest_report.md with daily highlights on top and Top-10 sections below."""
    stats = payload["stats"]
    articles = payload["articles"]
    sources = payload["sources"]
    highlights = payload.get("daily_highlights")
    gen_display = _format_utc8_display(payload["generated_at"])

    lines: list[str] = [
        f"# 每日個資 / 資安 / AI 雷達報告（{payload['date']}）",
        "",
        f"- **產出時間**：`{gen_display} (UTC+8)`",
        f"- **今日總篇數**：**{stats['total_articles']}** 篇（個資 {stats['topic_counts']['privacy']} / 資安 {stats['topic_counts']['security']} / AI {stats['topic_counts']['ai']}）",
        f"- **來源健康度**：**{stats['successful_sources_total']} / {stats['enabled_sources_total']}**（含正常無新文 `ok_empty` {stats['empty_sources_total']} 個、失敗 {stats['failed_sources_total']} 個）",
        "",
    ]

    if isinstance(highlights, dict) and any(
        isinstance(highlights.get(k), list) and highlights.get(k)
        for k in ("privacy", "security", "ai")
    ):
        lines.append("## 今日重點摘要")
        lines.append("")
        if highlights.get("note"):
            lines.append(f"> {highlights['note']}")
            lines.append("")
        section_titles = {
            "privacy": "個資（Privacy）",
            "security": "資安（Security）",
            "ai": "AI（人工智慧）",
        }
        for key in ("privacy", "security", "ai"):
            bullets = highlights.get(key) or []
            if not bullets:
                continue
            lines.append(f"### {section_titles[key]}")
            lines.append("")
            for bullet in bullets:
                lines.append(f"- {bullet}")
            lines.append("")

    for topic_key in ("privacy", "security", "ai"):
        label = TOPIC_META[topic_key]["label"]
        topic_articles = [
            a for a in articles if topic_key in (a.get("topics") or [])
        ]
        topic_articles.sort(
            key=lambda x: (x.get("hot_score", 0), x.get("published_at", "")),
            reverse=True,
        )
        top_items = topic_articles[:top_n]

        lines.append(f"## {label} Top {top_n}（共 {len(topic_articles)} 篇）")
        lines.append("")
        if not top_items:
            lines.append("_本期無符合條件之文章。_")
            lines.append("")
            continue

        for idx, art in enumerate(top_items, start=1):
            title_zh = art.get("title_zh") or art.get("title_orig") or "(無標題)"
            title_orig = art.get("title_orig") or ""
            url = art.get("url") or "#"
            heat_label = art.get("heat_label") or ""
            hot_score = art.get("hot_score", 0)
            pub_str = _format_utc8_display(art.get("published_at", ""))
            src_name = art.get("source_name") or ""
            region_label = "台灣" if art.get("region") == "taiwan" else "國際"

            lines.append(f"{idx}. **[{title_zh}]({url})**")
            if art.get("is_translated") and title_orig and title_orig != title_zh:
                lines.append(f"   - 原文標題：{title_orig}")
            lines.append(
                f"   - 來源：{src_name}（{region_label}）｜熱度：{hot_score}（{heat_label}）｜發布時間：{pub_str} UTC+8"
            )
        lines.append("")

    lines.append("## 來源抓取狀態總覽")
    lines.append("")
    lines.append("| 來源 | 地區 | 類型 | 狀態 | 抓取篇數 | 備註 |")
    lines.append("| --- | --- | --- | --- | ---: | --- |")
    for src in sources:
        region_str = "台灣" if src.get("region") == "taiwan" else "國際"
        type_str = "媒體" if src.get("source_type") == "media" else "社群"
        status_str = src.get("status", "unknown")
        if src.get("fallback_used"):
            status_str += " (備援)"
        msg = str(src.get("message") or "").replace("|", "\\|").replace("\n", " ")[:120]
        lines.append(
            f"| {src.get('name', '')} | {region_str} | {type_str} | `{status_str}` | {src.get('count', 0)} | {msg} |"
        )
    lines.append("")

    return "\n".join(lines)


def _safe_embed_json(payload: dict[str, Any]) -> str:
    """Serialize JSON safely for inline <script type='application/json'> embedding."""
    raw = json.dumps(payload, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render_dashboard_html(payload: dict[str, Any]) -> str:
    """Render a completely self-contained, zero-CDN static HTML dashboard with SVG trend chart."""
    embedded_json = _safe_embed_json(payload)
    date_str = payload.get("date", "")
    gen_display = _format_utc8_display(payload.get("generated_at", ""))

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Daily Tech Radar｜每日個資・資安・AI 雷達 ({date_str})</title>
  <style>
    :root {{
      --bg: #f4f6f9;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --border: #e2e8f0;
      --text: #0f172a;
      --text-muted: #64748b;
      --accent: #2563eb;
      --accent-soft: #dbeafe;
      --privacy-bg: #f3e8ff;
      --privacy-fg: #6b21a8;
      --security-bg: #fee2e2;
      --security-fg: #991b1b;
      --ai-bg: #dcfce7;
      --ai-fg: #166534;
      --line-privacy: #9333ea;
      --line-security: #dc2626;
      --line-ai: #16a34a;
      --line-total: #2563eb;
      --grid-line: #e2e8f0;
      --trans-bg: #fef3c7;
      --trans-fg: #92400e;
      --ok-fg: #15803d;
      --warn-fg: #b45309;
      --fail-fg: #b91c1c;
      --hint-bg: #eff6ff;
      --hint-border: #bfdbfe;
      --hint-fg: #1e40af;
      --shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
    }}

    [data-theme="dark"] {{
      --bg: #0b1120;
      --surface: #111827;
      --surface-alt: #1e293b;
      --border: #334155;
      --text: #f1f5f9;
      --text-muted: #94a3b8;
      --accent: #60a5fa;
      --accent-soft: #1e3a8a;
      --privacy-bg: #3b0764;
      --privacy-fg: #e9d5ff;
      --security-bg: #450a0a;
      --security-fg: #fecaca;
      --ai-bg: #052e16;
      --ai-fg: #bbf7d0;
      --line-privacy: #c084fc;
      --line-security: #f87171;
      --line-ai: #4ade80;
      --line-total: #60a5fa;
      --grid-line: #334155;
      --trans-bg: #451a03;
      --trans-fg: #fde68a;
      --ok-fg: #4ade80;
      --warn-fg: #fbbf24;
      --fail-fg: #f87171;
      --hint-bg: #172554;
      --hint-border: #1e40af;
      --hint-fg: #bfdbfe;
      --shadow: 0 2px 6px rgba(0, 0, 0, 0.35);
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }}

    .container {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 20px 16px 48px;
    }}

    header {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 20px;
    }}

    .brand h1 {{
      margin: 0;
      font-size: 1.5rem;
      letter-spacing: -0.01em;
    }}

    .brand p {{
      margin: 4px 0 0;
      font-size: 0.875rem;
      color: var(--text-muted);
    }}

    .header-actions {{
      display: flex;
      gap: 8px;
      align-items: center;
    }}

    .btn {{
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 7px 12px;
      border-radius: 8px;
      cursor: pointer;
      font-size: 0.85rem;
      font-weight: 500;
      transition: border-color 0.15s ease, background 0.15s ease;
    }}

    .btn:hover {{
      border-color: var(--accent);
    }}

    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }}

    .kpi-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      box-shadow: var(--shadow);
    }}

    .kpi-label {{
      font-size: 0.8rem;
      color: var(--text-muted);
      margin-bottom: 4px;
    }}

    .kpi-value {{
      font-size: 1.55rem;
      font-weight: 700;
      line-height: 1.2;
    }}

    .kpi-sub {{
      font-size: 0.75rem;
      color: var(--text-muted);
      margin-top: 4px;
    }}

    /* Daily 3-column highlights section */
    .highlights-section {{
      margin-bottom: 18px;
    }}

    .highlights-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 8px;
      margin-bottom: 10px;
    }}

    .highlights-header h2 {{
      margin: 0;
      font-size: 1.08rem;
      font-weight: 700;
    }}

    .highlights-note {{
      font-size: 0.78rem;
      color: var(--text-muted);
    }}

    .highlights-grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
    }}

    @media (max-width: 860px) {{
      .highlights-grid {{
        grid-template-columns: 1fr;
      }}
    }}

    .highlight-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      box-shadow: var(--shadow);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}

    .highlight-card-title {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 0.94rem;
      font-weight: 700;
      margin: 0;
    }}

    .highlight-list {{
      margin: 0;
      padding-left: 18px;
      font-size: 0.86rem;
      color: var(--text);
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}

    .highlight-list li {{
      line-height: 1.48;
    }}

    /* Zero-CDN Inline SVG Trend Chart */
    .trend-section {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      margin-bottom: 18px;
      box-shadow: var(--shadow);
    }}

    .trend-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 10px;
    }}

    .trend-header h2 {{
      margin: 0;
      font-size: 1.05rem;
      font-weight: 700;
    }}

    .trend-legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 10px;
    }}

    .legend-btn {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text);
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.8rem;
      cursor: pointer;
      transition: opacity 0.15s ease;
    }}

    .legend-btn.muted {{
      opacity: 0.4;
      text-decoration: line-through;
    }}

    .legend-swatch {{
      width: 14px;
      height: 3px;
      border-radius: 2px;
      display: inline-block;
    }}

    .legend-swatch-dashed {{
      width: 14px;
      height: 0;
      border-top: 2px dashed var(--line-total);
      display: inline-block;
    }}

    .trend-chart-wrap {{
      position: relative;
      width: 100%;
    }}

    .trend-svg {{
      width: 100%;
      height: auto;
      display: block;
      overflow: visible;
    }}

    .trend-tooltip {{
      position: absolute;
      pointer-events: none;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 0.78rem;
      color: var(--text);
      box-shadow: 0 4px 12px rgba(15, 23, 42, 0.18);
      min-width: 165px;
      z-index: 20;
      display: none;
    }}

    .trend-tooltip-date {{
      font-weight: 700;
      margin-bottom: 4px;
      border-bottom: 1px solid var(--border);
      padding-bottom: 3px;
    }}

    .trend-tooltip-row {{
      display: flex;
      justify-content: space-between;
      gap: 10px;
      line-height: 1.45;
    }}

    .trend-notice {{
      margin-top: 8px;
      font-size: 0.8rem;
      color: var(--text-muted);
      text-align: center;
    }}

    .browser-hint {{
      background: var(--hint-bg);
      border: 1px solid var(--hint-border);
      color: var(--hint-fg);
      border-radius: 10px;
      padding: 10px 14px;
      font-size: 0.84rem;
      margin-bottom: 16px;
    }}

    .controls {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      margin-bottom: 18px;
      box-shadow: var(--shadow);
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}

    .control-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }}

    .pill-group {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }}

    .group-label {{
      font-size: 0.8rem;
      color: var(--text-muted);
      font-weight: 600;
      margin-right: 2px;
    }}

    .pill {{
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text);
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 0.82rem;
      cursor: pointer;
    }}

    .pill.active {{
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
      font-weight: 600;
    }}

    .input-control, .select-control {{
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text);
      padding: 7px 11px;
      border-radius: 8px;
      font-size: 0.86rem;
    }}

    .input-control {{
      flex: 1 1 240px;
      min-width: 200px;
    }}

    .select-control {{
      min-width: 140px;
    }}

    .status-drawer {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 16px;
      margin-bottom: 16px;
      box-shadow: var(--shadow);
    }}

    .status-drawer summary {{
      cursor: pointer;
      font-size: 0.88rem;
      font-weight: 600;
      color: var(--text);
    }}

    .status-table-wrap {{
      overflow-x: auto;
      margin-top: 10px;
    }}

    table.status-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.82rem;
    }}

    table.status-table th, table.status-table td {{
      padding: 6px 8px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      white-space: nowrap;
    }}

    table.status-table td.msg-col {{
      white-space: normal;
      max-width: 360px;
      color: var(--text-muted);
    }}

    .status-ok {{ color: var(--ok-fg); font-weight: 600; }}
    .status-ok_empty {{ color: var(--warn-fg); font-weight: 600; }}
    .status-fail {{ color: var(--fail-fg); font-weight: 600; }}
    .status-disabled {{ color: var(--text-muted); }}

    .result-bar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 12px;
      font-size: 0.85rem;
      color: var(--text-muted);
    }}

    .article-list {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 12px;
    }}

    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      box-shadow: var(--shadow);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}

    .card-top {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
    }}

    .card-body {{
      display: flex;
      gap: 14px;
      align-items: flex-start;
    }}

    .card-main {{
      flex: 1 1 auto;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}

    .card-thumb {{
      width: 148px;
      height: 98px;
      object-fit: cover;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      flex-shrink: 0;
    }}

    @media (max-width: 640px) {{
      .card-body {{
        flex-direction: column;
      }}
      .card-thumb {{
        width: 100%;
        height: 160px;
      }}
    }}

    .badges {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }}

    .badge {{
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 600;
    }}

    .badge-privacy {{ background: var(--privacy-bg); color: var(--privacy-fg); }}
    .badge-security {{ background: var(--security-bg); color: var(--security-fg); }}
    .badge-ai {{ background: var(--ai-bg); color: var(--ai-fg); }}
    .badge-translated {{ background: var(--trans-bg); color: var(--trans-fg); }}
    .badge-meta {{
      background: var(--surface-alt);
      color: var(--text-muted);
      border: 1px solid var(--border);
      font-weight: 500;
    }}

    .score-pill {{
      font-size: 0.78rem;
      font-weight: 700;
      padding: 3px 9px;
      border-radius: 8px;
      background: var(--accent-soft);
      color: var(--accent);
      white-space: nowrap;
    }}

    .card-title {{
      margin: 0;
      font-size: 1.06rem;
      font-weight: 700;
      line-height: 1.4;
    }}

    .card-title a {{
      color: var(--text);
      text-decoration: none;
    }}

    .card-title a:hover {{
      color: var(--accent);
      text-decoration: underline;
    }}

    .orig-title {{
      font-size: 0.83rem;
      color: var(--text-muted);
    }}

    .card-summary {{
      margin: 0;
      font-size: 0.88rem;
      color: var(--text-muted);
    }}

    .card-footer {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      font-size: 0.8rem;
      color: var(--text-muted);
      padding-top: 6px;
      border-top: 1px solid var(--border);
    }}

    .empty-state {{
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 12px;
      padding: 36px 16px;
      text-align: center;
      color: var(--text-muted);
    }}

    footer {{
      margin-top: 32px;
      text-align: center;
      font-size: 0.78rem;
      color: var(--text-muted);
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="brand">
        <h1>Daily Tech Radar｜個資・資安・AI 媒體社群雷達</h1>
        <p id="meta-subtitle">資料更新：{gen_display} (UTC+8)｜零外部 CDN 靜態儀表板</p>
      </div>
      <div class="header-actions">
        <button id="theme-toggle" class="btn" type="button">切換深色模式</button>
      </div>
    </header>

    <section class="kpi-grid" id="kpi-grid" aria-label="今日統計摘要"></section>

    <section class="highlights-section" id="highlights-section" aria-label="今日重點摘要" style="display:none;">
      <div class="highlights-header">
        <h2>今日重點摘要</h2>
        <span class="highlights-note" id="highlights-note"></span>
      </div>
      <div class="highlights-grid" id="highlights-grid"></div>
    </section>

    <section class="trend-section" id="trend-section" aria-label="三大議題聲量趨勢圖">
      <div class="trend-header">
        <h2>三大議題聲量趨勢圖</h2>
        <div class="pill-group" id="trend-range-pills">
          <button class="pill active" data-range="7" type="button">近 7 天</button>
          <button class="pill" data-range="30" type="button">近 30 天</button>
          <button class="pill" data-range="all" type="button">全部</button>
        </div>
      </div>
      <div class="trend-legend" id="trend-legend">
        <button class="legend-btn" data-series="privacy" type="button">
          <span class="legend-swatch" style="background:var(--line-privacy)"></span>個資 (privacy)
        </button>
        <button class="legend-btn" data-series="security" type="button">
          <span class="legend-swatch" style="background:var(--line-security)"></span>資安 (security)
        </button>
        <button class="legend-btn" data-series="ai" type="button">
          <span class="legend-swatch" style="background:var(--line-ai)"></span>AI (ai)
        </button>
        <button class="legend-btn" data-series="total" type="button">
          <span class="legend-swatch-dashed"></span>總篇數
        </button>
      </div>
      <div class="trend-chart-wrap" id="trend-chart-wrap">
        <svg id="trend-svg" class="trend-svg" viewBox="0 0 820 260" role="img" aria-label="每日個資、資安、AI 聲量折線圖"></svg>
        <div id="trend-tooltip" class="trend-tooltip" role="tooltip"></div>
      </div>
      <div id="trend-notice" class="trend-notice"></div>
    </section>

    <div class="browser-hint" role="note">
      提示：點擊標題開啟原文，如需閱讀完整中文內容可直接使用瀏覽器翻譯功能。
    </div>

    <details class="status-drawer" id="source-status-drawer">
      <summary id="source-status-summary">來源抓取健康狀態明細</summary>
      <div class="status-table-wrap">
        <table class="status-table">
          <thead>
            <tr>
              <th>來源</th>
              <th>地區</th>
              <th>類型</th>
              <th>狀態</th>
              <th>原始篇數</th>
              <th>說明</th>
            </tr>
          </thead>
          <tbody id="source-status-body"></tbody>
        </table>
      </div>
    </details>

    <section class="controls" aria-label="篩選與排序">
      <div class="control-row">
        <div class="pill-group" id="topic-pills">
          <span class="group-label">議題：</span>
          <button class="pill active" data-value="all" type="button">全部</button>
          <button class="pill" data-value="privacy" type="button">個資</button>
          <button class="pill" data-value="security" type="button">資安</button>
          <button class="pill" data-value="ai" type="button">AI</button>
        </div>
        <div class="pill-group" id="region-pills">
          <span class="group-label">地區：</span>
          <button class="pill active" data-value="all" type="button">全部</button>
          <button class="pill" data-value="taiwan" type="button">台灣</button>
          <button class="pill" data-value="international" type="button">國際</button>
        </div>
        <div class="pill-group" id="type-pills">
          <span class="group-label">類型：</span>
          <button class="pill active" data-value="all" type="button">全部</button>
          <button class="pill" data-value="media" type="button">媒體</button>
          <button class="pill" data-value="community" type="button">社群</button>
        </div>
      </div>

      <div class="control-row">
        <input
          id="search-input"
          class="input-control"
          type="search"
          placeholder="搜尋中文標題、原文標題、摘要或來源..."
          aria-label="關鍵字搜尋"
        />
        <select id="source-select" class="select-control" aria-label="依來源篩選">
          <option value="all">全部來源</option>
        </select>
        <select id="sort-select" class="select-control" aria-label="排序方式">
          <option value="hot_score">依熱度排序</option>
          <option value="published_at">依發布時間排序</option>
        </select>
        <button id="reset-btn" class="btn" type="button">重設篩選</button>
      </div>
    </section>

    <div class="result-bar">
      <span id="result-count">載入中...</span>
      <span id="translation-info"></span>
    </div>

    <main id="article-list" class="article-list"></main>

    <footer>
      Daily Tech Radar • All timestamps in UTC+8 • Zero external CDN dependencies
    </footer>
  </div>

  <script id="radar-data" type="application/json">{embedded_json}</script>
  <script>
    (function () {{
      "use strict";

      function safeStorageGet(key, fallback) {{
        try {{
          var val = window.localStorage.getItem(key);
          return val !== null ? val : fallback;
        }} catch (err) {{
          return fallback;
        }}
      }}

      function safeStorageSet(key, value) {{
        try {{
          window.localStorage.setItem(key, String(value));
          return true;
        }} catch (err) {{
          return false;
        }}
      }}

      function escapeHtml(str) {{
        return String(str || "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }}

      function sanitizeUrl(url) {{
        var trimmed = String(url || "").trim();
        if (/^https?:\\/\\//i.test(trimmed)) {{
          return trimmed;
        }}
        return "";
      }}

      function formatTimeUtc8(isoStr) {{
        if (!isoStr) return "";
        var m = String(isoStr).match(/^(\\d{{4}}-\\d{{2}}-\\d{{2}})T(\\d{{2}}:\\d{{2}})/);
        if (m) return m[1] + " " + m[2] + " UTC+8";
        return String(isoStr);
      }}

      var TOPIC_LABELS = {{
        privacy: "個資",
        security: "資安",
        ai: "AI"
      }};

      var STATUS_LABELS = {{
        ok: "正常 (ok)",
        ok_empty: "無新文 (ok_empty)",
        fail: "失敗 (fail)",
        disabled: "停用 (disabled)"
      }};

      var rawEl = document.getElementById("radar-data");
      var payload = {{
        articles: [],
        sources: [],
        stats: {{ topic_counts: {{}} }},
        translation_stats: {{}},
        daily_highlights: null,
        trend_history: []
      }};
      try {{
        payload = JSON.parse(rawEl ? rawEl.textContent : "{{}}");
      }} catch (err) {{
        payload = {{
          articles: [],
          sources: [],
          stats: {{ topic_counts: {{}} }},
          translation_stats: {{}},
          daily_highlights: null,
          trend_history: []
        }};
      }}

      var state = {{
        topic: "all",
        region: "all",
        sourceType: "all",
        sourceId: "all",
        sortBy: "hot_score",
        query: "",
        trendRange: "7",
        visibleSeries: {{
          privacy: true,
          security: true,
          ai: true,
          total: true
        }}
      }};

      // Theme initialization with safeStorageGet/Set
      var themeBtn = document.getElementById("theme-toggle");
      function applyTheme(theme) {{
        document.documentElement.setAttribute("data-theme", theme);
        if (themeBtn) {{
          themeBtn.textContent = theme === "dark" ? "切換淺色模式" : "切換深色模式";
        }}
      }}

      var preferredDark = false;
      try {{
        preferredDark = !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      }} catch (err) {{
        preferredDark = false;
      }}
      var initialTheme = safeStorageGet("daily_tech_radar_theme", preferredDark ? "dark" : "light");
      applyTheme(initialTheme === "dark" ? "dark" : "light");

      if (themeBtn) {{
        themeBtn.addEventListener("click", function () {{
          var current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
          var next = current === "dark" ? "light" : "dark";
          applyTheme(next);
          safeStorageSet("daily_tech_radar_theme", next);
        }});
      }}

      function renderKpis() {{
        var stats = payload.stats || {{}};
        var tc = stats.topic_counts || {{}};
        var kpis = [
          {{
            label: "今日總篇數",
            value: stats.total_articles || 0,
            sub: "台灣 " + (stats.taiwan_count || 0) + "｜國際 " + (stats.international_count || 0)
          }},
          {{
            label: "個資 (Privacy)",
            value: tc.privacy || 0,
            sub: "隱私法規・資料外洩"
          }},
          {{
            label: "資安 (Security)",
            value: tc.security || 0,
            sub: "漏洞修補・威脅情報"
          }},
          {{
            label: "AI 人工智慧",
            value: tc.ai || 0,
            sub: "模型發布・治理安全"
          }},
          {{
            label: "成功來源 / 總啟用來源",
            value: (stats.successful_sources_total || 0) + " / " + (stats.enabled_sources_total || 0),
            sub: "含 ok_empty " + (stats.empty_sources_total || 0) + "｜失敗 " + (stats.failed_sources_total || 0)
          }}
        ];
        var grid = document.getElementById("kpi-grid");
        if (!grid) return;
        grid.innerHTML = kpis.map(function (k) {{
          return (
            '<div class="kpi-card">' +
              '<div class="kpi-label">' + escapeHtml(k.label) + '</div>' +
              '<div class="kpi-value">' + escapeHtml(k.value) + '</div>' +
              '<div class="kpi-sub">' + escapeHtml(k.sub) + '</div>' +
            '</div>'
          );
        }}).join("");
      }}

      function renderHighlights() {{
        var section = document.getElementById("highlights-section");
        var grid = document.getElementById("highlights-grid");
        var noteEl = document.getElementById("highlights-note");
        var hl = payload.daily_highlights;
        if (!section || !grid) return;

        if (!hl || typeof hl !== "object") {{
          section.style.display = "none";
          return;
        }}

        var defs = [
          {{ key: "privacy", label: "個資", title: "個資（Privacy）" }},
          {{ key: "security", label: "資安", title: "資安（Security）" }},
          {{ key: "ai", label: "AI", title: "AI（人工智慧）" }}
        ];
        var hasContent = defs.some(function (d) {{
          return Array.isArray(hl[d.key]) && hl[d.key].length > 0;
        }});

        if (!hasContent) {{
          section.style.display = "none";
          return;
        }}

        section.style.display = "block";
        if (noteEl) {{
          noteEl.textContent = hl.note || "";
        }}

        grid.innerHTML = defs.map(function (d) {{
          var bullets = Array.isArray(hl[d.key]) && hl[d.key].length
            ? hl[d.key]
            : ["今日無重大相關動態"];
          var listItems = bullets.map(function (item) {{
            return "<li>" + escapeHtml(item) + "</li>";
          }}).join("");
          return (
            '<div class="highlight-card">' +
              '<h3 class="highlight-card-title">' +
                '<span class="badge badge-' + escapeHtml(d.key) + '">' + escapeHtml(d.label) + "</span>" +
                "<span>" + escapeHtml(d.title) + "</span>" +
              "</h3>" +
              '<ul class="highlight-list">' + listItems + "</ul>" +
            "</div>"
          );
        }}).join("");
      }}

      // --- Zero-CDN Native Inline SVG Trend Chart ---
      var SERIES_DEFS = [
        {{ key: "total", field: "total_count", label: "總篇數", colorVar: "var(--line-total)", dashed: true }},
        {{ key: "privacy", field: "privacy_count", label: "個資", colorVar: "var(--line-privacy)", dashed: false }},
        {{ key: "security", field: "security_count", label: "資安", colorVar: "var(--line-security)", dashed: false }},
        {{ key: "ai", field: "ai_count", label: "AI", colorVar: "var(--line-ai)", dashed: false }}
      ];

      function getFilteredTrendRows() {{
        var allRows = Array.isArray(payload.trend_history) ? payload.trend_history.slice() : [];
        allRows.sort(function (a, b) {{
          return String(a.date || "").localeCompare(String(b.date || ""));
        }});
        if (state.trendRange === "7") {{
          return allRows.slice(-7);
        }}
        if (state.trendRange === "30") {{
          return allRows.slice(-30);
        }}
        return allRows;
      }}

      function renderTrendChart() {{
        var svg = document.getElementById("trend-svg");
        var noticeEl = document.getElementById("trend-notice");
        var tooltipEl = document.getElementById("trend-tooltip");
        if (!svg) return;
        if (tooltipEl) tooltipEl.style.display = "none";

        var rows = getFilteredTrendRows();
        var W = 820;
        var H = 260;
        var padL = 48;
        var padR = 24;
        var padT = 20;
        var padB = 38;
        var plotW = W - padL - padR;
        var plotH = H - padT - padB;

        if (!rows.length) {{
          svg.innerHTML =
            '<text x="' + (W / 2) + '" y="' + (H / 2) + '" text-anchor="middle" fill="var(--text-muted)" font-size="13">' +
            "尚無歷史聲量紀錄" +
            "</text>";
          if (noticeEl) noticeEl.textContent = "累積 2 天以上資料後將顯示完整趨勢線";
          return;
        }}

        var maxVal = 1;
        rows.forEach(function (r) {{
          SERIES_DEFS.forEach(function (s) {{
            if (state.visibleSeries[s.key]) {{
              var v = Number(r[s.field]) || 0;
              if (v > maxVal) maxVal = v;
            }}
          }});
        }});
        // Round Y-axis max neatly upward
        var step = Math.max(1, Math.ceil(maxVal / 4));
        var yMax = step * 4;

        function xPos(idx) {{
          if (rows.length === 1) return padL + plotW / 2;
          return padL + (idx / (rows.length - 1)) * plotW;
        }}

        function yPos(val) {{
          var ratio = (Number(val) || 0) / Math.max(1, yMax);
          return padT + plotH - ratio * plotH;
        }}

        var parts = [];

        // Y-axis gridlines & labels
        for (var g = 0; g <= 4; g++) {{
          var yVal = g * step;
          var y = yPos(yVal);
          parts.push(
            '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '" stroke="var(--grid-line)" stroke-width="1" />'
          );
          parts.push(
            '<text x="' + (padL - 8) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" fill="var(--text-muted)" font-size="11">' + yVal + "</text>"
          );
        }}

        // X-axis baseline & thinned date labels
        parts.push(
          '<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="var(--border)" stroke-width="1.2" />'
        );
        var labelInterval = rows.length > 10 ? Math.ceil(rows.length / 8) : 1;
        rows.forEach(function (r, idx) {{
          if (idx % labelInterval !== 0 && idx !== rows.length - 1) return;
          var x = xPos(idx);
          var shortDate = String(r.date || "").slice(5) || String(r.date || "");
          parts.push(
            '<text x="' + x.toFixed(1) + '" y="' + (H - 14) + '" text-anchor="middle" fill="var(--text-muted)" font-size="11">' +
            escapeHtml(shortDate) +
            "</text>"
          );
        }});

        // Vertical hover guide line (hidden until hover)
        parts.push(
          '<line id="trend-crosshair" x1="0" y1="' + padT + '" x2="0" y2="' + (padT + plotH) + '" stroke="var(--border)" stroke-width="1.2" stroke-dasharray="3,3" style="display:none" />'
        );

        // Series lines & data point circles
        SERIES_DEFS.forEach(function (s) {{
          if (!state.visibleSeries[s.key]) return;
          if (rows.length >= 2) {{
            var pts = rows.map(function (r, idx) {{
              return xPos(idx).toFixed(1) + "," + yPos(r[s.field]).toFixed(1);
            }}).join(" ");
            parts.push(
              '<polyline class="trend-line trend-line-' + s.key + '" fill="none" stroke="' + s.colorVar + '" stroke-width="' + (s.dashed ? "1.8" : "2.4") + '" stroke-linejoin="round" stroke-linecap="round"' +
              (s.dashed ? ' stroke-dasharray="6,4"' : "") +
              ' points="' + pts + '" />'
            );
          }}
          rows.forEach(function (r, idx) {{
            var cx = xPos(idx).toFixed(1);
            var cy = yPos(r[s.field]).toFixed(1);
            parts.push(
              '<circle class="trend-dot trend-dot-' + s.key + '" data-idx="' + idx + '" cx="' + cx + '" cy="' + cy + '" r="' + (rows.length === 1 ? "5.5" : "4") + '" fill="' + s.colorVar + '" stroke="var(--surface)" stroke-width="1.5" />'
            );
          }});
        }});

        // Transparent interactive hover columns for reliable tooltip triggering
        var colW = rows.length === 1 ? plotW : plotW / Math.max(1, rows.length - 1);
        rows.forEach(function (r, idx) {{
          var xCenter = xPos(idx);
          var rx = Math.max(padL, xCenter - colW / 2);
          var rw = Math.min(W - padR, xCenter + colW / 2) - rx;
          parts.push(
            '<rect class="trend-hit" data-idx="' + idx + '" x="' + rx.toFixed(1) + '" y="' + padT + '" width="' + Math.max(12, rw).toFixed(1) + '" height="' + plotH + '" fill="transparent" style="cursor:pointer" />'
          );
        }});

        svg.innerHTML = parts.join("");

        if (noticeEl) {{
          if (rows.length < 2) {{
            noticeEl.textContent = "目前累積 1 天紀錄，累積 2 天以上資料後將顯示完整趨勢線";
          }} else {{
            noticeEl.textContent = "顯示 " + rows[0].date + " 至 " + rows[rows.length - 1].date + "（共 " + rows.length + " 天）｜移至資料點查看明細";
          }}
        }}

        // Attach hover listeners via event delegation on SVG
        svg._trendRows = rows;
        svg._xPos = xPos;
      }}

      var trendSvg = document.getElementById("trend-svg");
      var trendWrap = document.getElementById("trend-chart-wrap");
      var trendTooltip = document.getElementById("trend-tooltip");
      if (trendSvg) {{
        trendSvg.addEventListener("mousemove", function (ev) {{
          var target = ev.target;
          var idxAttr = target && target.getAttribute ? target.getAttribute("data-idx") : null;
          if (idxAttr === null || !trendSvg._trendRows) return;
          var idx = parseInt(idxAttr, 10);
          var row = trendSvg._trendRows[idx];
          if (!row) return;

          var crosshair = document.getElementById("trend-crosshair");
          if (crosshair && trendSvg._xPos) {{
            var xVal = trendSvg._xPos(idx).toFixed(1);
            crosshair.setAttribute("x1", xVal);
            crosshair.setAttribute("x2", xVal);
            crosshair.style.display = "block";
          }}

          if (trendTooltip && trendWrap) {{
            trendTooltip.innerHTML =
              '<div class="trend-tooltip-date">' + escapeHtml(row.date) + "</div>" +
              '<div class="trend-tooltip-row"><span>總篇數</span><strong>' + escapeHtml(row.total_count) + "</strong></div>" +
              '<div class="trend-tooltip-row"><span style="color:var(--line-privacy)">個資</span><strong>' + escapeHtml(row.privacy_count) + "</strong></div>" +
              '<div class="trend-tooltip-row"><span style="color:var(--line-security)">資安</span><strong>' + escapeHtml(row.security_count) + "</strong></div>" +
              '<div class="trend-tooltip-row"><span style="color:var(--line-ai)">AI</span><strong>' + escapeHtml(row.ai_count) + "</strong></div>" +
              '<div class="trend-tooltip-row"><span>成功來源</span><strong>' + escapeHtml(row.sources_ok_count) + " / " + escapeHtml(row.sources_total_count) + "</strong></div>";
            trendTooltip.style.display = "block";
            var rect = trendWrap.getBoundingClientRect ? trendWrap.getBoundingClientRect() : {{ left: 0, top: 0, width: 820 }};
            var relX = (ev.clientX || 0) - rect.left;
            var relY = (ev.clientY || 0) - rect.top;
            var leftPx = relX + 14;
            if (leftPx + 185 > (rect.width || 820)) {{
              leftPx = Math.max(8, relX - 185);
            }}
            trendTooltip.style.left = leftPx + "px";
            trendTooltip.style.top = Math.max(8, relY - 24) + "px";
          }}
        }});

        trendSvg.addEventListener("mouseleave", function () {{
          var crosshair = document.getElementById("trend-crosshair");
          if (crosshair) crosshair.style.display = "none";
          if (trendTooltip) trendTooltip.style.display = "none";
        }});
      }}

      var rangePills = document.getElementById("trend-range-pills");
      if (rangePills) {{
        rangePills.addEventListener("click", function (ev) {{
          var btn = ev.target && ev.target.closest ? ev.target.closest(".pill") : null;
          if (!btn) return;
          state.trendRange = btn.getAttribute("data-range") || "7";
          rangePills.querySelectorAll(".pill").forEach(function (el) {{
            el.classList.toggle("active", el === btn);
          }});
          renderTrendChart();
        }});
      }}

      var trendLegend = document.getElementById("trend-legend");
      if (trendLegend) {{
        trendLegend.addEventListener("click", function (ev) {{
          var btn = ev.target && ev.target.closest ? ev.target.closest(".legend-btn") : null;
          if (!btn) return;
          var key = btn.getAttribute("data-series");
          if (!key || !(key in state.visibleSeries)) return;
          state.visibleSeries[key] = !state.visibleSeries[key];
          btn.classList.toggle("muted", !state.visibleSeries[key]);
          renderTrendChart();
        }});
      }}

      function renderSourceStatus() {{
        var sources = payload.sources || [];
        var tbody = document.getElementById("source-status-body");
        var summaryEl = document.getElementById("source-status-summary");
        var stats = payload.stats || {{}};
        if (summaryEl) {{
          summaryEl.textContent =
            "來源抓取健康狀態明細（成功 " +
            (stats.successful_sources_total || 0) +
            " / 啟用 " +
            (stats.enabled_sources_total || 0) +
            "，含 ok_empty）";
        }}
        if (!tbody) return;
        tbody.innerHTML = sources.map(function (s) {{
          var st = s.status || "fail";
          var stText = STATUS_LABELS[st] || st;
          if (s.fallback_used) stText += " [備援]";
          return (
            "<tr>" +
              "<td>" + escapeHtml(s.name) + "</td>" +
              "<td>" + (s.region === "taiwan" ? "台灣" : "國際") + "</td>" +
              "<td>" + (s.source_type === "media" ? "媒體" : "社群") + "</td>" +
              '<td class="status-' + escapeHtml(st) + '">' + escapeHtml(stText) + "</td>" +
              "<td>" + escapeHtml(s.count || 0) + "</td>" +
              '<td class="msg-col">' + escapeHtml(s.message || "") + "</td>" +
            "</tr>"
          );
        }}).join("");

        var select = document.getElementById("source-select");
        if (select) {{
          var seen = {{}};
          var opts = ['<option value="all">全部來源</option>'];
          (payload.articles || []).forEach(function (a) {{
            if (a.source_id && !seen[a.source_id]) {{
              seen[a.source_id] = true;
              opts.push(
                '<option value="' + escapeHtml(a.source_id) + '">' + escapeHtml(a.source_name) + "</option>"
              );
            }}
          }});
          select.innerHTML = opts.join("");
        }}
      }}

      function renderArticles() {{
        var articles = (payload.articles || []).slice();
        var q = state.query.trim().toLowerCase();

        var filtered = articles.filter(function (a) {{
          if (state.topic !== "all" && (a.topics || []).indexOf(state.topic) === -1) return false;
          if (state.region !== "all" && a.region !== state.region) return false;
          if (state.sourceType !== "all" && a.source_type !== state.sourceType) return false;
          if (state.sourceId !== "all" && a.source_id !== state.sourceId) return false;
          if (q) {{
            var haystack = [
              a.title_zh || "",
              a.title_orig || "",
              a.summary_zh || "",
              a.summary_orig || "",
              a.source_name || "",
              (a.mentioned_sources || []).join(" ")
            ].join(" ").toLowerCase();
            if (haystack.indexOf(q) === -1) return false;
          }}
          return true;
        }});

        filtered.sort(function (a, b) {{
          if (state.sortBy === "published_at") {{
            return String(b.published_at || "").localeCompare(String(a.published_at || ""));
          }}
          var diff = (Number(b.hot_score) || 0) - (Number(a.hot_score) || 0);
          if (diff !== 0) return diff;
          return String(b.published_at || "").localeCompare(String(a.published_at || ""));
        }});

        var countEl = document.getElementById("result-count");
        if (countEl) {{
          countEl.textContent = "顯示 " + filtered.length + " / " + articles.length + " 篇文章";
        }}

        var transEl = document.getElementById("translation-info");
        if (transEl) {{
          var ts = payload.translation_stats || {{}};
          var translated = (payload.stats && payload.stats.translated_count) || 0;
          if (!ts.enabled) {{
            transEl.textContent = "卡片翻譯：省額度模式（預設保留原文，上方提供每日重點摘要）";
          }} else if (ts.api_key_configured) {{
            transEl.textContent = "卡片已翻譯 " + translated + " 篇（模型：" + (ts.model || "gemini-2.5-flash") + "）";
          }} else {{
            transEl.textContent = "未設定 GEMINI_API_KEY，保留原文顯示";
          }}
        }}

        var listEl = document.getElementById("article-list");
        if (!listEl) return;

        if (!filtered.length) {{
          listEl.innerHTML = '<div class="empty-state">目前篩選條件下沒有符合的文章，請調整篩選或搜尋關鍵字。</div>';
          return;
        }}

        listEl.innerHTML = filtered.map(function (a) {{
          var titleZh = a.title_zh || a.title_orig || "(無標題)";
          var titleOrig = a.title_orig || "";
          var summaryZh = a.summary_zh || a.summary_orig || "";
          var safeHref = sanitizeUrl(a.url) || "#";
          var safeImg = sanitizeUrl(a.image_url);
          var isTrans = !!a.is_translated;

          var topicBadges = (a.topics || []).map(function (t) {{
            return '<span class="badge badge-' + escapeHtml(t) + '">' + escapeHtml(TOPIC_LABELS[t] || t) + "</span>";
          }}).join("");

          var transBadge = isTrans ? '<span class="badge badge-translated">已翻譯</span>' : "";
          var regionBadge = '<span class="badge badge-meta">' + (a.region === "taiwan" ? "台灣" : "國際") + "</span>";
          var typeBadge = '<span class="badge badge-meta">' + (a.source_type === "media" ? "媒體" : "社群") + "</span>";

          var origHtml = (isTrans && titleOrig && titleOrig !== titleZh)
            ? '<div class="orig-title">原文：' + escapeHtml(titleOrig) + "</div>"
            : "";

          var summaryHtml = summaryZh
            ? '<p class="card-summary">' + escapeHtml(summaryZh) + "</p>"
            : "";

          var thumbHtml = safeImg
            ? '<img class="card-thumb" src="' + escapeHtml(safeImg) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display=\\'none\\'" />'
            : "";

          var sourcesText = (a.mentioned_sources && a.mentioned_sources.length > 1)
            ? a.mentioned_sources.join("、")
            : (a.source_name || "");

          return (
            '<article class="card">' +
              '<div class="card-top">' +
                '<div class="badges">' + topicBadges + transBadge + regionBadge + typeBadge + "</div>" +
                '<span class="score-pill">熱度 ' + escapeHtml(a.hot_score) + "｜" + escapeHtml(a.heat_label || "") + "</span>" +
              "</div>" +
              '<div class="card-body">' +
                thumbHtml +
                '<div class="card-main">' +
                  '<h2 class="card-title"><a href="' + escapeHtml(safeHref) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(titleZh) + "</a></h2>" +
                  origHtml +
                  summaryHtml +
                "</div>" +
              "</div>" +
              '<div class="card-footer">' +
                "<span>來源：" + escapeHtml(sourcesText) + "</span>" +
                "<span>發布：" + escapeHtml(formatTimeUtc8(a.published_at)) + "</span>" +
              "</div>" +
            "</article>"
          );
        }}).join("");
      }}

      function bindPillGroup(containerId, stateKey) {{
        var container = document.getElementById(containerId);
        if (!container) return;
        container.addEventListener("click", function (ev) {{
          var btn = ev.target && ev.target.closest ? ev.target.closest(".pill") : null;
          if (!btn) return;
          var val = btn.getAttribute("data-value") || "all";
          state[stateKey] = val;
          container.querySelectorAll(".pill").forEach(function (el) {{
            el.classList.toggle("active", el === btn);
          }});
          renderArticles();
        }});
      }}

      bindPillGroup("topic-pills", "topic");
      bindPillGroup("region-pills", "region");
      bindPillGroup("type-pills", "sourceType");

      var searchInput = document.getElementById("search-input");
      if (searchInput) {{
        searchInput.addEventListener("input", function (ev) {{
          state.query = ev.target.value || "";
          renderArticles();
        }});
      }}

      var sourceSelect = document.getElementById("source-select");
      if (sourceSelect) {{
        sourceSelect.addEventListener("change", function (ev) {{
          state.sourceId = ev.target.value || "all";
          renderArticles();
        }});
      }}

      var sortSelect = document.getElementById("sort-select");
      if (sortSelect) {{
        sortSelect.addEventListener("change", function (ev) {{
          state.sortBy = ev.target.value || "hot_score";
          renderArticles();
        }});
      }}

      var resetBtn = document.getElementById("reset-btn");
      if (resetBtn) {{
        resetBtn.addEventListener("click", function () {{
          state.topic = "all";
          state.region = "all";
          state.sourceType = "all";
          state.sourceId = "all";
          state.sortBy = "hot_score";
          state.query = "";
          if (searchInput) searchInput.value = "";
          if (sourceSelect) sourceSelect.value = "all";
          if (sortSelect) sortSelect.value = "hot_score";
          ["topic-pills", "region-pills", "type-pills"].forEach(function (id) {{
            var g = document.getElementById(id);
            if (!g) return;
            g.querySelectorAll(".pill").forEach(function (el) {{
              el.classList.toggle("active", el.getAttribute("data-value") === "all");
            }});
          }});
          renderArticles();
        }});
      }}

      renderKpis();
      renderHighlights();
      renderTrendChart();
      renderSourceStatus();
      renderArticles();
    }})();
  </script>
</body>
</html>
"""


def build_outputs(
    articles: list[dict[str, Any]],
    source_statuses: list[dict[str, Any]],
    translation_stats: dict[str, Any],
    daily_highlights: dict[str, Any] | None = None,
    summary_stats: dict[str, Any] | None = None,
    reference_now: datetime.datetime | None = None,
    data_dir: Path = DATA_DIR,
    reports_dir: Path = REPORTS_DIR,
    docs_dir: Path = DOCS_DIR,
) -> dict[str, Path]:
    """Write trend_history.csv, daily/latest JSON, Markdown report, and zero-CDN HTML dashboard."""
    ref = (reference_now or now_utc8()).astimezone(TZ_UTC8)
    data_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    stats = compute_summary_stats(articles, source_statuses)
    date_str = ref.strftime("%Y-%m-%d")
    trend_csv_path = data_dir / "trend_history.csv"
    trend_history = update_trend_history(
        date_str=date_str,
        total_count=stats["total_articles"],
        privacy_count=stats["topic_counts"]["privacy"],
        security_count=stats["topic_counts"]["security"],
        ai_count=stats["topic_counts"]["ai"],
        sources_ok_count=stats["successful_sources_total"],
        sources_total_count=stats["enabled_sources_total"],
        csv_path=trend_csv_path,
    )

    payload = build_payload(
        articles=articles,
        source_statuses=source_statuses,
        translation_stats=translation_stats,
        daily_highlights=daily_highlights,
        summary_stats=summary_stats,
        trend_history=trend_history,
        reference_now=ref,
    )

    daily_json_path = data_dir / f"{payload['date']}.json"
    latest_json_path = data_dir / "latest.json"
    report_md_path = reports_dir / "latest_report.md"
    dashboard_html_path = docs_dir / "index.html"

    serialized = json.dumps(payload, ensure_ascii=False, indent=2)
    daily_json_path.write_text(serialized, encoding="utf-8")
    latest_json_path.write_text(serialized, encoding="utf-8")

    report_md_path.write_text(render_markdown_report(payload), encoding="utf-8")
    dashboard_html_path.write_text(render_dashboard_html(payload), encoding="utf-8")

    return {
        "trend_csv": trend_csv_path,
        "daily_json": daily_json_path,
        "latest_json": latest_json_path,
        "report_md": report_md_path,
        "dashboard_html": dashboard_html_path,
    }


def rebuild_from_latest_json(
    data_dir: Path = DATA_DIR,
    reports_dir: Path = REPORTS_DIR,
    docs_dir: Path = DOCS_DIR,
) -> dict[str, Path]:
    """Regenerate report & HTML dashboard directly from data/latest.json + trend_history.csv."""
    ensure_output_dirs()
    latest_path = data_dir / "latest.json"
    payload = json.loads(latest_path.read_text(encoding="utf-8"))
    trend_csv_path = data_dir / "trend_history.csv"
    if trend_csv_path.exists():
        payload["trend_history"] = load_trend_history(trend_csv_path)
    report_md_path = reports_dir / "latest_report.md"
    dashboard_html_path = docs_dir / "index.html"
    report_md_path.write_text(render_markdown_report(payload), encoding="utf-8")
    dashboard_html_path.write_text(render_dashboard_html(payload), encoding="utf-8")
    return {
        "latest_json": latest_path,
        "report_md": report_md_path,
        "dashboard_html": dashboard_html_path,
    }


if __name__ == "__main__":
    rebuild_from_latest_json()
