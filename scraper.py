"""
Scrapes gas prices from:
  US  — AAA Gas Prices  (https://gasprices.aaa.com/)
  EU  — GlobalPetrolPrices per-country pages

No API keys required.
"""

import logging
import re
import time

import requests
from bs4 import BeautifulSoup

from config import EU_COUNTRIES, LITERS_PER_GALLON, SCRAPE_HEADERS, US_LOCATIONS

logger = logging.getLogger(__name__)

AAA_MAIN_URL = "https://gasprices.aaa.com/"
AAA_STATE_URL = "https://gasprices.aaa.com/state-gas-price-averages/"

# GlobalPetrolPrices URL slug per country
EU_URL_SLUGS: dict[str, str] = {
    "United Kingdom": "United-Kingdom",
    "Germany": "Germany",
    "France": "France",
    "Norway": "Norway",
    "Spain": "Spain",
    "Italy": "Italy",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_price(text: str) -> float | None:
    clean = re.sub(r"[^\d.]", "", text.strip())
    try:
        val = float(clean)
        return val if val > 0 else None
    except ValueError:
        return None


def _get(url: str, session: requests.Session) -> BeautifulSoup | None:
    try:
        resp = session.get(url, headers=SCRAPE_HEADERS, timeout=20)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "lxml")
    except Exception as exc:
        logger.error("GET %s failed: %s", url, exc)
        return None


# ---------------------------------------------------------------------------
# US — AAA
# ---------------------------------------------------------------------------

def _scrape_national_avg(soup: BeautifulSoup) -> float | None:
    """
    AAA main page renders the national avg in elements like:
      <p class="price-text price-text--red">Today's AAA National Average $3.539 ...</p>
      <p class="numb">$3.539 ...</p>
    """
    # Strategy 1: look for .numb which contains just the price
    el = soup.select_one(".numb")
    if el:
        p = _parse_price(el.get_text())
        if p and 1.5 < p < 10.0:
            return p

    # Strategy 2: any element whose text contains "National Average" followed by a price
    for tag in soup.find_all(string=re.compile(r"National Average", re.I)):
        parent = tag.find_parent()
        if parent is None:
            continue
        combined = parent.get_text()
        m = re.search(r"\$(\d+\.\d{2,3})", combined)
        if m:
            p = float(m.group(1))
            if 1.5 < p < 10.0:
                return p

    # Strategy 3: first $X.XXX pattern in the page body
    for tag in soup.find_all(string=re.compile(r"\$\d+\.\d{3}")):
        p = _parse_price(tag)
        if p and 1.5 < p < 10.0:
            return p

    return None


def _scrape_state_table(soup: BeautifulSoup) -> dict[str, float]:
    """
    AAA state averages table structure:
      <th>State</th><th class="regular">Regular</th>...
      <td><a href="...?state=CA">California</a></td>
      <td class="regular" style="display: table-cell;">$5.290</td>
    """
    results: dict[str, float] = {}
    target_states = {v for v in US_LOCATIONS.values() if v is not None}

    table = soup.find("table")
    if table is None:
        logger.warning("No <table> found on AAA state page")
        return results

    rows = table.find_all("tr")

    # Determine which column index is "regular"
    regular_col = 1
    header_cols = rows[0].find_all(["th", "td"]) if rows else []
    for i, th in enumerate(header_cols):
        if "regular" in th.get_text().lower():
            regular_col = i
            break

    for row in rows[1:]:
        cols = row.find_all("td")
        if len(cols) <= regular_col:
            continue
        # State name is inside an <a> tag
        a = cols[0].find("a")
        state_name = (a.get_text(strip=True) if a else cols[0].get_text(strip=True))
        if state_name not in target_states:
            continue
        price = _parse_price(cols[regular_col].get_text())
        if price and 1.5 < price < 10.0:
            results[state_name] = price
            logger.info("  %s: $%.3f", state_name, price)

    return results


def scrape_us_prices() -> dict[str, float]:
    """Returns {display_name: price_per_gallon} for all US locations."""
    session = requests.Session()
    results: dict[str, float] = {}

    # National average from main page
    logger.info("Fetching AAA main page…")
    soup_main = _get(AAA_MAIN_URL, session)
    if soup_main:
        nat = _scrape_national_avg(soup_main)
        if nat:
            results["National Avg"] = nat
            logger.info("  National Avg: $%.3f", nat)

    time.sleep(1)

    # State averages
    logger.info("Fetching AAA state averages page…")
    soup_state = _get(AAA_STATE_URL, session)
    if soup_state:
        state_data = _scrape_state_table(soup_state)
        # Map AAA state names → our display names
        state_to_display = {v: k for k, v in US_LOCATIONS.items() if v}
        for aaa_name, price in state_data.items():
            display = state_to_display.get(aaa_name, aaa_name)
            results[display] = price

    return results


# ---------------------------------------------------------------------------
# EU — GlobalPetrolPrices individual country pages
# ---------------------------------------------------------------------------
# Each country page has a small table:
#   Row 0: [Country, "Gasoline prices"]
#   Row 1: ["Current price", "2.20"]
#   Row 2: ["Measure", "USD/Liter"]
# We grab the "Current price" value from the first table and convert to $/gal.

def _scrape_one_country(country: str, session: requests.Session) -> float | None:
    slug = EU_URL_SLUGS.get(country)
    if not slug:
        logger.warning("No URL slug for %s", country)
        return None

    url = f"https://www.globalpetrolprices.com/{slug}/gasoline_prices/"
    soup = _get(url, session)
    if soup is None:
        return None

    tables = soup.find_all("table")
    for table in tables:
        rows = table.find_all("tr")
        usd_liter: float | None = None
        for row in rows:
            cols = [c.get_text(strip=True) for c in row.find_all(["th", "td"])]
            if len(cols) >= 2 and cols[0].lower() == "current price":
                usd_liter = _parse_price(cols[1])
            # Confirm measure is USD/Liter (not local currency)
            if usd_liter and len(cols) >= 2 and "usd" in cols[1].lower():
                break  # measure row confirms USD

        if usd_liter and 0.5 < usd_liter < 5.0:
            gal = round(usd_liter * LITERS_PER_GALLON, 3)
            logger.info("  %s: $%.3f/L → $%.3f/gal", country, usd_liter, gal)
            return gal

    logger.warning("Could not parse price for %s", country)
    return None


def scrape_eu_prices() -> dict[str, float]:
    """Returns {country_name: price_per_gallon_usd}."""
    session = requests.Session()
    results: dict[str, float] = {}

    for country in EU_COUNTRIES:
        logger.info("Fetching %s…", country)
        price = _scrape_one_country(country, session)
        if price:
            results[country] = price
        time.sleep(1.5)  # polite delay between requests

    return results


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def fetch_all_prices() -> list[dict]:
    """
    Scrape all prices and return DB-ready records:
      [{'location': str, 'region': str, 'price_per_gallon': float}, ...]
    """
    logger.info("=== Scraping US prices ===")
    us = scrape_us_prices()

    time.sleep(2)

    logger.info("=== Scraping EU prices ===")
    eu = scrape_eu_prices()

    records: list[dict] = []

    for display_name in US_LOCATIONS:
        if display_name in us:
            records.append(
                {"location": display_name, "region": "US", "price_per_gallon": us[display_name]}
            )

    for country in EU_COUNTRIES:
        if country in eu:
            records.append(
                {"location": country, "region": "EU", "price_per_gallon": eu[country]}
            )

    logger.info("Fetched %d price records total", len(records))
    return records
