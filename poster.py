"""
Builds Discord embeds and posts them (with chart images) via webhook.
"""

import json
import logging
from datetime import datetime

import pytz
import requests

from charts import generate_all_charts
from config import (
    CHART_FILENAMES,
    CHART_PERIOD_LABELS,
    CHART_PERIODS,
    EU_COUNTRIES,
    TIMEZONE,
    US_LOCATIONS,
    WEBHOOK_URL,
)
from database import get_latest_prices

logger = logging.getLogger(__name__)

# ── Emoji maps ───────────────────────────────────────────────────────────────
EU_FLAGS: dict[str, str] = {
    "United Kingdom": "🇬🇧",
    "Germany": "🇩🇪",
    "France": "🇫🇷",
    "Norway": "🇳🇴",
    "Spain": "🇪🇸",
    "Italy": "🇮🇹",
}
US_ICONS: dict[str, str] = {
    "National Avg": "🇺🇸",
    "California": "🌴",
    "Texas": "⭐",
    "New York": "🗽",
    "Florida": "☀️",
    "Minnesota": "❄️",
    "Washington": "🌲",
}

EMBED_COLOR_MAIN = 0xFFA500   # orange
EMBED_COLOR_CHART = 0x1F6FEB  # blue


def _fmt(price: float) -> str:
    return f"${price:.3f}"


def _build_price_embed(
    us_prices: list[tuple[str, float]],
    eu_prices: list[tuple[str, float]],
    timestamp_str: str,
) -> dict:
    us_lines = "\n".join(
        f"{US_ICONS.get(loc, '🔹')} **{loc}**: {_fmt(p)}"
        for loc, p in us_prices
    ) or "_No data_"

    eu_lines = "\n".join(
        f"{EU_FLAGS.get(loc, '🔸')} **{loc}**: {_fmt(p)}"
        for loc, p in eu_prices
    ) or "_No data_"

    return {
        "title": "⛽  Turd Gas — Current Prices",
        "description": (
            f"Regular unleaded, USD per gallon — **{timestamp_str}**\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        ),
        "color": EMBED_COLOR_MAIN,
        "fields": [
            {"name": "🇺🇸  United States", "value": us_lines, "inline": True},
            {
                "name": "🌍  Europe (converted to USD/gal)",
                "value": eu_lines,
                "inline": True,
            },
        ],
        "footer": {
            "text": "Sources: AAA Gas Prices • GlobalPetrolPrices.com"
        },
    }


def _build_chart_embed(days: int, filename: str) -> dict:
    return {
        "title": f"📈  {CHART_PERIOD_LABELS[days]} Price Trend",
        "color": EMBED_COLOR_CHART,
        "image": {"url": f"attachment://{filename}"},
    }


def post_to_discord() -> bool:
    """Fetch latest DB prices, generate charts, and POST to Discord."""
    prices = get_latest_prices()
    if not prices:
        logger.warning("No prices in DB yet — skipping Discord post")
        return False

    tz = pytz.timezone(TIMEZONE)
    now = datetime.now(tz)
    ts_str = now.strftime("%B %-d, %Y  %-I:%M %p ET")

    us_prices = [(loc, price) for loc, region, price in prices if region == "US"]
    eu_prices = [(loc, price) for loc, region, price in prices if region == "EU"]

    # Sort US: national first, then alphabetical
    us_order = list(US_LOCATIONS.keys())
    us_prices.sort(key=lambda x: us_order.index(x[0]) if x[0] in us_order else 99)

    # Sort EU by config order
    eu_order = EU_COUNTRIES
    eu_prices.sort(key=lambda x: eu_order.index(x[0]) if x[0] in eu_order else 99)

    # Build chart images
    logger.info("Generating charts…")
    charts = generate_all_charts()

    # Build embeds
    embeds = [_build_price_embed(us_prices, eu_prices, ts_str)]
    for days in CHART_PERIODS:
        if days in charts:
            embeds.append(_build_chart_embed(days, CHART_FILENAMES[days]))

    # Build multipart payload
    # files[N] = chart attachments; payload_json as form field
    files: dict = {}
    file_index = 0
    for days in CHART_PERIODS:
        if days in charts:
            fname = CHART_FILENAMES[days]
            files[f"files[{file_index}]"] = (fname, charts[days], "image/png")
            file_index += 1

    data = {"payload_json": json.dumps({"username": "Turd Gas", "embeds": embeds})}

    logger.info("Posting to Discord (%d embeds, %d charts)…", len(embeds), file_index)
    try:
        resp = requests.post(WEBHOOK_URL, files=files, data=data, timeout=30)
        if resp.ok:
            logger.info("Discord post successful (HTTP %d)", resp.status_code)
            return True
        else:
            logger.error(
                "Discord post failed — HTTP %d: %s",
                resp.status_code,
                resp.text[:300],
            )
            return False
    except Exception as exc:
        logger.error("Discord post exception: %s", exc)
        return False
