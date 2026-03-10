WEBHOOK_URL = (
    "https://discord.com/api/webhooks/1480929697486471241/"
    "6r7CQpPDUga-zkaTTQYZWnU_osX1SQSwl_PCDpoNVST0uKQ7ah2t5ESva1Pi_yn9lH1y"
)

DB_PATH = "gas_prices.db"

# US locations: display name -> state name as it appears on AAA table
# None means national average (scraped separately)
US_LOCATIONS = {
    "National Avg": None,
    "California": "California",
    "Texas": "Texas",
    "New York": "New York",
    "Florida": "Florida",
    "Minnesota": "Minnesota",
    "Washington": "Washington",
}

# EU countries to track (must match names on GlobalPetrolPrices.com)
EU_COUNTRIES = [
    "United Kingdom",
    "Germany",
    "France",
    "Norway",
    "Spain",
    "Italy",
]

# Posting schedule (Eastern Time) — hours in 24h format
POST_HOURS = [8, 12, 18]
TIMEZONE = "America/New_York"

# Chart periods in days
CHART_PERIODS = [7, 30, 90]
CHART_PERIOD_LABELS = {7: "1 Week", 30: "1 Month", 90: "3 Months"}
CHART_FILENAMES = {7: "chart_7d.png", 30: "chart_30d.png", 90: "chart_90d.png"}

# Unit conversion
LITERS_PER_GALLON = 3.785411784

# HTTP request headers
SCRAPE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}
