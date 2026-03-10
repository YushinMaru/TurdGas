# Turd Gas ⛽

Scrapes gas prices (no API keys) and posts rich Discord embeds 3× daily.

## Tracked locations

| Region | Locations |
|--------|-----------|
| 🇺🇸 US | National Avg, California, Texas, New York, Florida, Minnesota, Washington |
| 🌍 EU | United Kingdom, Germany, France, Norway, Spain, Italy |

EU prices are converted from USD/litre → USD/gallon.

## Sources

- **US**: [AAA Gas Prices](https://gasprices.aaa.com/)
- **EU**: [GlobalPetrolPrices.com](https://www.globalpetrolprices.com/gasoline_prices/)

## Setup

```bash
pip install -r requirements.txt
python main.py
```

## Usage

```
python main.py               # start bot (scrapes now, then runs at 8am/12pm/6pm ET)
python main.py --no-post     # scrape & save only, no immediate Discord post
python main.py --post-only   # post current DB data to Discord, then exit
python main.py --scrape-only # scrape & save once, then exit
```

## Files

| File | Purpose |
|------|---------|
| `config.py` | Webhook URL, locations, schedule |
| `database.py` | SQLite read/write |
| `scraper.py` | Web scraping logic |
| `charts.py` | Matplotlib chart generation |
| `poster.py` | Discord embed builder & webhook poster |
| `main.py` | Entry point & APScheduler |
| `gas_prices.db` | Created automatically on first run |
| `turd_gas.log` | Log file |
