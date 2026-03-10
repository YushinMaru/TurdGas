import sqlite3
from datetime import datetime, timezone

from config import DB_PATH


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS gas_prices (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp        TEXT    NOT NULL,
                location         TEXT    NOT NULL,
                region           TEXT    NOT NULL,
                price_per_gallon REAL    NOT NULL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_loc_ts "
            "ON gas_prices (location, timestamp)"
        )
        conn.commit()


def save_prices(prices: list[dict]):
    """
    prices: list of dicts with keys: location, region, price_per_gallon
    """
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        conn.executemany(
            "INSERT INTO gas_prices (timestamp, location, region, price_per_gallon) "
            "VALUES (?, ?, ?, ?)",
            [(ts, p["location"], p["region"], p["price_per_gallon"]) for p in prices],
        )
        conn.commit()


def get_latest_prices() -> list[tuple]:
    """Return the most recent price for each location as (location, region, price)."""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("""
            SELECT location, region, price_per_gallon
            FROM gas_prices
            WHERE (location, timestamp) IN (
                SELECT location, MAX(timestamp) FROM gas_prices GROUP BY location
            )
            ORDER BY region DESC, location
        """).fetchall()
    return rows


def get_history(location: str, days: int) -> list[tuple]:
    """Return (timestamp, price_per_gallon) rows for the last N days."""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT timestamp, price_per_gallon
            FROM gas_prices
            WHERE location = ?
              AND timestamp >= datetime('now', ? || ' days')
            ORDER BY timestamp
            """,
            (location, f"-{days}"),
        ).fetchall()
    return rows


def get_all_locations() -> list[tuple]:
    """Return (location, region) for every tracked location that has data."""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT DISTINCT location, region FROM gas_prices ORDER BY region DESC, location"
        ).fetchall()
    return rows
