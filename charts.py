"""
Generates dark-themed price-history charts for 7, 30, and 90 day windows.
Returns BytesIO PNG buffers for direct attachment to Discord messages.
"""

import io
import logging
from datetime import datetime

import matplotlib
matplotlib.use("Agg")  # headless backend — must be set before importing pyplot
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

from config import CHART_PERIOD_LABELS, CHART_PERIODS
from database import get_all_locations, get_history

logger = logging.getLogger(__name__)

# ── Colour palette ──────────────────────────────────────────────────────────
BG = "#0d1117"
PANEL = "#161b22"
GRID = "#21262d"
TEXT = "#c9d1d9"
ACCENT = "#58a6ff"

US_COLORS = [
    "#ff7b72",  # red
    "#ffa657",  # orange
    "#e3b341",  # yellow
    "#3fb950",  # green
    "#79c0ff",  # blue
    "#d2a8ff",  # purple
    "#f0f6fc",  # white
]
EU_COLORS = [
    "#238636",  # dark green
    "#1f6feb",  # dark blue
    "#8957e5",  # violet
    "#db6d28",  # burnt orange
    "#2ea043",  # mid green
    "#1158c7",  # mid blue
]


def _setup_axes(ax, title: str):
    ax.set_facecolor(PANEL)
    ax.set_title(title, color=TEXT, fontsize=13, fontweight="bold", pad=10)
    ax.set_xlabel("Date", color=TEXT, fontsize=9)
    ax.set_ylabel("USD / Gallon", color=TEXT, fontsize=9)
    ax.tick_params(colors=TEXT, labelsize=8)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.9)


def generate_chart(days: int) -> io.BytesIO | None:
    """Return a PNG BytesIO for the given time window, or None if no data."""
    locations = get_all_locations()
    if not locations:
        return None

    fig, ax = plt.subplots(figsize=(11, 5), facecolor=BG)
    label = CHART_PERIOD_LABELS.get(days, f"{days}d")
    _setup_axes(ax, f"Gas Prices — {label}")

    plotted = 0
    us_idx = eu_idx = 0

    for location, region in locations:
        history = get_history(location, days)
        if not history:
            continue

        try:
            timestamps = [
                datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S") for row in history
            ]
        except ValueError:
            continue
        prices = [row[1] for row in history]

        if region == "US":
            color = US_COLORS[us_idx % len(US_COLORS)]
            ls = "-"
            lw = 1.8
            us_idx += 1
        else:
            color = EU_COLORS[eu_idx % len(EU_COLORS)]
            ls = "--"
            lw = 1.4
            eu_idx += 1

        ax.plot(
            timestamps,
            prices,
            color=color,
            linewidth=lw,
            linestyle=ls,
            marker="o",
            markersize=2.5,
            label=location,
        )
        plotted += 1

    if plotted == 0:
        plt.close(fig)
        return None

    # ── x-axis formatting ───────────────────────────────────────────────────
    if days <= 7:
        ax.xaxis.set_major_locator(mdates.DayLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%a %-m/%-d"))
    elif days <= 30:
        ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=0))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%-m/%-d"))
    else:
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    plt.setp(ax.xaxis.get_majorticklabels(), rotation=25, ha="right", fontsize=7)

    # ── legend ──────────────────────────────────────────────────────────────
    leg = ax.legend(
        loc="upper left",
        fontsize=7,
        framealpha=0.4,
        facecolor=BG,
        edgecolor=GRID,
        labelcolor=TEXT,
        ncol=2,
    )

    # Add a note about line styles
    fig.text(
        0.99, 0.01,
        "— solid: US   -- dashed: EU",
        ha="right", va="bottom",
        fontsize=7, color=TEXT, alpha=0.6,
        transform=fig.transFigure,
    )

    plt.tight_layout(pad=1.5)

    buf = io.BytesIO()
    plt.savefig(buf, format="png", dpi=130, facecolor=BG, bbox_inches="tight")
    buf.seek(0)
    plt.close(fig)
    return buf


def generate_all_charts() -> dict[int, io.BytesIO]:
    """Return {days: BytesIO} for all configured chart periods."""
    charts: dict[int, io.BytesIO] = {}
    for days in CHART_PERIODS:
        logger.info("Generating %d-day chart…", days)
        buf = generate_chart(days)
        if buf:
            charts[days] = buf
        else:
            logger.warning("No chart data for %d-day window", days)
    return charts
