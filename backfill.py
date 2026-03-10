#!/usr/bin/env python3
"""
One-time historical backfill script.

US data  — EIA weekly retail gasoline series (real historical prices)
EU data  — GlobalPetrolPrices 1-month and 3-month anchors, weekly interpolation

Run once:
    python backfill.py
"""

import logging
import re
import time
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

from config import EU_COUNTRIES, LITERS_PER_GALLON, SCRAPE_HEADERS
from database import init_db, save_prices
from scraper import EU_URL_SLUGS, _get, _parse_price

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)-8s]  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("backfill")

TODAY = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
CUTOFF = TODAY - timedelta(days=92)   # slightly beyond 90 days

# EIA series codes: display_name -> EIA area code
EIA_SERIES = {
    "National Avg": "NUS",
    "California":   "SCA",
    "Texas":        "STX",
    "New York":     "SNY",
    "Florida":      "SFL",
    "Minnesota":    "SMN",
    "Washington":   "SWA",
}

EIA_BASE = (
    "https://www.eia.gov/dnav/pet/hist/"
    "LeafHandler.ashx?n=PET&s=EMM_EPMR_PTE_{code}_DPG&f=W"
)


# ---------------------------------------------------------------------------
# EIA parsing
# ---------------------------------------------------------------------------

def _parse_eia_table(soup: BeautifulSoup) -> dict[datetime, float]:
    """
    EIA table row format:
      ["2026-Mar", "03/02", "3.015", "03/09", "3.502", "", "", ""]
    Each row: year-month col, then pairs (MM/DD, value) for up to 5 weeks.
    """
    records: dict[datetime, float] = {}

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 10:
            continue

        for row in rows:
            cols = [c.get_text(strip=True) for c in row.find_all("td")]
            if not cols:
                continue
            m = re.match(r"(\d{4})-([A-Za-z]{3})$", cols[0])
            if not m:
                continue

            year = int(m.group(1))
            month_str = m.group(2)

            # Month abbreviation → number
            try:
                month_num = datetime.strptime(month_str, "%b").month
            except ValueError:
                continue

            # Pairs at indices 1,2 / 3,4 / 5,6 / 7,8 / 9,10
            i = 1
            while i + 1 < len(cols):
                date_str = cols[i]
                value_str = cols[i + 1]
                i += 2

                if not date_str or not value_str:
                    continue
                # date_str is "MM/DD"
                try:
                    mm, dd = date_str.split("/")
                    dt = datetime(year, int(mm), int(dd), 12, 0, tzinfo=timezone.utc)
                except (ValueError, AttributeError):
                    continue

                if dt < CUTOFF:
                    continue

                price = _parse_price(value_str)
                if price and 1.0 < price < 12.0:
                    records[dt] = price

        if records:
            break  # found the right table

    return records


def fetch_eia_history(location: str, code: str, session: requests.Session) -> dict[datetime, float]:
    url = EIA_BASE.format(code=code)
    logger.info("  EIA %s (%s)…", location, code)
    try:
        resp = session.get(url, headers=SCRAPE_HEADERS, timeout=60)
        resp.raise_for_status()
    except Exception as exc:
        logger.warning("  EIA fetch failed for %s: %s", location, exc)
        return {}

    soup = BeautifulSoup(resp.text, "lxml")
    records = _parse_eia_table(soup)
    logger.info("  → %d weekly points for %s", len(records), location)
    return records


# ---------------------------------------------------------------------------
# EU interpolation from GlobalPetrolPrices anchors
# ---------------------------------------------------------------------------

def _parse_eu_anchors(country: str, session: requests.Session) -> dict[str, float] | None:
    """
    Scrape country page and return USD/liter prices for:
      current, 1mo_ago, 3mo_ago
    Returns None if scraping fails.
    """
    slug = EU_URL_SLUGS.get(country)
    if not slug:
        return None

    url = f"https://www.globalpetrolprices.com/{slug}/gasoline_prices/"
    soup = _get(url, session)
    if soup is None:
        return None

    tables = soup.find_all("table")

    current_usd_liter: float | None = None
    local_prices: dict[str, float] = {}

    for table in tables:
        rows = table.find_all("tr")
        header = [c.get_text(strip=True).lower() for c in rows[0].find_all(["th", "td"])] if rows else []

        # Table 0: current USD price
        if "measure" in " ".join(header) or any(
            "usd" in str(r.get_text()).lower() for r in rows
        ):
            for row in rows:
                cols = [c.get_text(strip=True) for c in row.find_all("td")]
                if len(cols) >= 2 and cols[0].lower() == "current price":
                    p = _parse_price(cols[1])
                    if p and 0.5 < p < 5.0:
                        current_usd_liter = p

        # Table 1: local currency history with percent changes
        if "percent change" in " ".join(header):
            for row in rows:
                cols = [c.get_text(strip=True) for c in row.find_all("td")]
                if len(cols) < 3:
                    continue
                label = cols[0].lower()
                pct_str = cols[2].replace("%", "").strip()
                try:
                    pct = float(pct_str.replace("+", "").replace("-", "-"))
                    # pct = % change from anchor to NOW (positive = now is higher)
                    if "current" in label:
                        local_prices["current"] = 0.0  # no change
                    elif "one month" in label:
                        local_prices["1mo"] = pct
                    elif "three month" in label:
                        local_prices["3mo"] = pct
                except ValueError:
                    pass

    if current_usd_liter is None:
        logger.warning("  No USD price found for %s", country)
        return None

    # Convert percent changes to historical USD/liter prices
    # pct = (current - past) / past * 100  →  past = current / (1 + pct/100)
    result = {"current": current_usd_liter}
    for key, pct in local_prices.items():
        if key == "current":
            continue
        try:
            result[key] = current_usd_liter / (1 + pct / 100)
        except ZeroDivisionError:
            pass

    logger.info(
        "  %s anchors: current=%.3f, 1mo=%.3f, 3mo=%.3f (USD/L)",
        country,
        result.get("current", 0),
        result.get("1mo", 0),
        result.get("3mo", 0),
    )
    return result


def _interpolate_eu_weekly(anchors: dict[str, float]) -> dict[datetime, float]:
    """
    Given USD/liter anchors {current, 1mo, 3mo}, generate weekly data points
    going back 90 days, linearly interpolated between anchors.
    Returns {datetime: price_per_gallon}.
    """
    records: dict[datetime, float] = {}

    p_now = anchors.get("current")
    p_1mo = anchors.get("1mo")
    p_3mo = anchors.get("3mo")

    if p_now is None:
        return records

    # Define anchor datetimes
    t_now = TODAY
    t_1mo = TODAY - timedelta(days=30)
    t_3mo = TODAY - timedelta(days=90)

    def lerp(t: datetime, t0: datetime, t1: datetime, v0: float, v1: float) -> float:
        span = (t1 - t0).total_seconds()
        if span == 0:
            return v0
        frac = (t - t0).total_seconds() / span
        return v0 + (v1 - v0) * frac

    # Walk backward in 7-day steps from TODAY to ~90 days ago
    t = t_now - timedelta(days=7)
    while t >= CUTOFF:
        if p_1mo is not None and t >= t_1mo:
            # Between 1mo-ago and now
            usd_liter = lerp(t, t_1mo, t_now, p_1mo, p_now)
        elif p_3mo is not None and t >= t_3mo:
            # Between 3mo-ago and 1mo-ago
            v0 = p_3mo
            v1 = p_1mo if p_1mo is not None else p_now
            t1 = t_1mo if p_1mo is not None else t_now
            usd_liter = lerp(t, t_3mo, t1, v0, v1)
        else:
            # Before 3mo anchor — flat extrapolation
            usd_liter = p_3mo if p_3mo is not None else p_now

        records[t] = round(usd_liter * LITERS_PER_GALLON, 3)
        t -= timedelta(days=7)

    return records


def fetch_eu_history(country: str, session: requests.Session) -> dict[datetime, float]:
    logger.info("  EU %s…", country)
    anchors = _parse_eu_anchors(country, session)
    if not anchors:
        return {}
    records = _interpolate_eu_weekly(anchors)
    logger.info("  → %d weekly points for %s", len(records), country)
    return records


# ---------------------------------------------------------------------------
# DB insertion (skip duplicates)
# ---------------------------------------------------------------------------

def _already_have(location: str, date: datetime) -> bool:
    """Return True if we already have a price for this location within ±1 day."""
    import sqlite3
    from config import DB_PATH
    day_before = (date - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    day_after = (date + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT 1 FROM gas_prices WHERE location = ? "
            "AND timestamp BETWEEN ? AND ? LIMIT 1",
            (location, day_before, day_after),
        ).fetchone()
    return row is not None


def insert_history(location: str, region: str, history: dict[datetime, float]):
    records = []
    skipped = 0
    for dt, price in sorted(history.items()):
        if _already_have(location, dt):
            skipped += 1
            continue
        records.append(
            {
                "location": location,
                "region": region,
                "price_per_gallon": price,
                # save_prices uses utcnow(); we fake it by directly inserting
                "_ts_override": dt.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

    if not records:
        logger.info("  %s: all %d points already in DB, skipped.", location, skipped)
        return

    # Direct insert with custom timestamps
    import sqlite3
    from config import DB_PATH
    with sqlite3.connect(DB_PATH) as conn:
        conn.executemany(
            "INSERT INTO gas_prices (timestamp, location, region, price_per_gallon) "
            "VALUES (?, ?, ?, ?)",
            [
                (r["_ts_override"], r["location"], r["region"], r["price_per_gallon"])
                for r in records
            ],
        )
        conn.commit()
    logger.info("  %s: inserted %d points (skipped %d existing).", location, len(records), skipped)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    init_db()
    session = requests.Session()

    # ── US: EIA weekly real data ─────────────────────────────────────────────
    logger.info("=== Backfilling US prices from EIA ===")
    national_history: dict[datetime, float] | None = None

    for display_name, code in EIA_SERIES.items():
        history = fetch_eia_history(display_name, code, session)

        if not history and display_name != "National Avg" and national_history:
            # EIA doesn't have state data → use national as a rough fallback
            logger.warning("  %s: no EIA state data, skipping.", display_name)
            time.sleep(1)
            continue

        if display_name == "National Avg" and history:
            national_history = history

        if history:
            insert_history(display_name, "US", history)

        time.sleep(2)  # polite delay between EIA requests

    # ── EU: GlobalPetrolPrices anchors + interpolation ────────────────────────
    logger.info("=== Backfilling EU prices from GlobalPetrolPrices ===")
    for country in EU_COUNTRIES:
        history = fetch_eu_history(country, session)
        if history:
            insert_history(country, "EU", history)
        time.sleep(2)

    logger.info("=== Backfill complete ===")
    logger.info("Run 'python main.py --post-only' to post updated charts.")


if __name__ == "__main__":
    main()
