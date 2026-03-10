#!/usr/bin/env python3
"""
Turd Gas — Gas price tracker & Discord poster.

Usage:
    python main.py               # run immediately, then schedule
    python main.py --no-post     # scrape & save only, skip first Discord post
    python main.py --post-only   # post whatever is in the DB right now, then exit
    python main.py --scrape-only # scrape & save, then exit (no scheduling)
"""

import logging
import sys

import pytz
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config import POST_HOURS, TIMEZONE
from database import init_db, save_prices
from poster import post_to_discord
from scraper import fetch_all_prices

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)-8s]  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("turd_gas.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("turd_gas")


# ── Core job ─────────────────────────────────────────────────────────────────

def scrape_and_save() -> int:
    """Scrape prices and persist them. Returns number of records saved."""
    records = fetch_all_prices()
    if records:
        save_prices(records)
        logger.info("Saved %d price records.", len(records))
    else:
        logger.warning("No price records fetched — nothing saved.")
    return len(records)


def run_update():
    """Full update cycle: scrape → save → post."""
    logger.info("━━━━  Starting update cycle  ━━━━")
    n = scrape_and_save()
    if n > 0:
        post_to_discord()
    logger.info("━━━━  Update cycle complete  ━━━━")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    args = set(sys.argv[1:])

    init_db()
    logger.info("Turd Gas bot initialised.")

    # ── One-shot modes ────────────────────────────────────────────────────────
    if "--post-only" in args:
        post_to_discord()
        return

    if "--scrape-only" in args:
        scrape_and_save()
        return

    # ── Normal mode: optional immediate run, then schedule ────────────────────
    if "--no-post" not in args:
        logger.info("Running initial update on startup…")
        run_update()
    else:
        logger.info("--no-post set; skipping initial Discord post (scraping only).")
        scrape_and_save()

    # ── Scheduler ─────────────────────────────────────────────────────────────
    tz = pytz.timezone(TIMEZONE)
    hours_csv = ",".join(str(h) for h in POST_HOURS)

    scheduler = BlockingScheduler(timezone=tz)
    scheduler.add_job(
        run_update,
        CronTrigger(hour=hours_csv, minute=0, timezone=tz),
        id="gas_update",
        name="Gas price update",
        misfire_grace_time=300,
    )

    time_strs = [f"{h % 12 or 12}{'am' if h < 12 else 'pm'}" for h in POST_HOURS]
    logger.info("Scheduler active — posting at %s ET each day.", ", ".join(time_strs))
    logger.info("Press Ctrl+C to stop.")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Turd Gas stopped.")


if __name__ == "__main__":
    main()
