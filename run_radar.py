"""Main entrypoint executing the strict Daily Tech Radar pipeline."""

from __future__ import annotations

import argparse
import logging
from typing import Any

from build_dashboard import build_outputs
from collector import collect_all_sources
from config import LOOKBACK_HOURS, ensure_output_dirs, is_card_translation_enabled, now_utc8
from processor import deduplicate_articles, filter_and_classify, score_and_rank_articles
from summarizer import generate_daily_highlights
from translator import translate_articles


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def run_pipeline(
    lookback_hours: int = LOOKBACK_HOURS,
    enable_card_translation: bool | None = None,
    skip_ai: bool = False,
) -> dict[str, Any]:
    """Execute the exact required pipeline order:
    1. Collect all enabled sources (with RSS thumbnail extraction & 200-char summary cap)
    2. Bilingual keyword pre-filter & time window (24-48h UTC+8)
    3. Cross-source deduplication (normalized original URL + original title)
    4. Optional batch translation to Traditional Chinese (controlled by ENABLE_CARD_TRANSLATION)
    5. Compute normalized 0-100 hot scores & generate 3-category daily_highlights (1 Gemini call)
    6. Output daily/latest JSON, Markdown report, and zero-CDN static HTML dashboard
    """
    ensure_output_dirs()
    ref_now = now_utc8()
    logger = logging.getLogger("daily_tech_radar")

    card_trans_flag = (
        enable_card_translation
        if enable_card_translation is not None
        else is_card_translation_enabled()
    )

    logger.info("=== Stage 1: Collecting sources & thumbnails (UTC+8 %s) ===", ref_now.isoformat())
    source_statuses, raw_articles = collect_all_sources(
        reference_now=ref_now,
        lookback_hours=lookback_hours,
    )
    logger.info(
        "Collected %d raw articles across %d configured sources.",
        len(raw_articles),
        len(source_statuses),
    )

    logger.info("=== Stage 2: Bilingual keyword pre-filter & time window (%dh) ===", lookback_hours)
    classified = filter_and_classify(
        raw_articles,
        reference_now=ref_now,
        lookback_hours=lookback_hours,
    )
    logger.info(
        "Retained %d topic-relevant articles within %dh window.",
        len(classified),
        lookback_hours,
    )

    logger.info("=== Stage 3: Cross-source deduplication (URL + original title) ===")
    deduped = deduplicate_articles(classified)
    logger.info("Deduplicated to %d unique stories.", len(deduped))

    logger.info(
        "=== Stage 4: Card translation (ENABLE_CARD_TRANSLATION=%s) ===",
        card_trans_flag,
    )
    translated, translation_stats = translate_articles(
        deduped,
        enable_translation=False if skip_ai else card_trans_flag,
        api_key="" if skip_ai else None,
        reference_now=ref_now,
    )
    logger.info("Translation summary: %s", translation_stats)

    logger.info("=== Stage 5: Final normalized hot score (0-100) & 3-category daily highlights ===")
    ranked = score_and_rank_articles(
        translated,
        reference_now=ref_now,
        lookback_hours=lookback_hours,
    )
    daily_highlights, summary_stats = generate_daily_highlights(
        ranked,
        api_key="" if skip_ai else None,
        reference_now=ref_now,
    )
    logger.info("Daily highlights summary: %s", summary_stats)

    logger.info("=== Stage 6: Building JSON, Markdown report & zero-CDN HTML dashboard ===")
    output_paths = build_outputs(
        articles=ranked,
        source_statuses=source_statuses,
        translation_stats=translation_stats,
        daily_highlights=daily_highlights,
        summary_stats=summary_stats,
        reference_now=ref_now,
    )
    logger.info("Generated outputs: %s", {k: str(v) for k, v in output_paths.items()})

    return {
        "generated_at": ref_now.isoformat(),
        "raw_count": len(raw_articles),
        "filtered_count": len(classified),
        "final_count": len(ranked),
        "source_statuses": source_statuses,
        "translation_stats": translation_stats,
        "summary_stats": summary_stats,
        "daily_highlights": daily_highlights,
        "output_paths": output_paths,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Daily Tech Radar pipeline.")
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=LOOKBACK_HOURS,
        help="Article lookback window in hours (default: 48).",
    )
    parser.add_argument(
        "--enable-card-translation",
        action="store_true",
        default=None,
        help="Force-enable per-card Gemini translation (overrides ENABLE_CARD_TRANSLATION).",
    )
    parser.add_argument(
        "--skip-ai",
        action="store_true",
        help="Skip all Gemini API calls (both card translation and daily highlights).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    args = parser.parse_args()
    configure_logging(verbose=args.verbose)
    run_pipeline(
        lookback_hours=args.lookback_hours,
        enable_card_translation=True if args.enable_card_translation else None,
        skip_ai=args.skip_ai,
    )


if __name__ == "__main__":
    main()
