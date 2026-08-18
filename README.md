# World Bank DataBank Explorer

A desktop app for pulling country indicator data (GDP, sector composition, population, etc.)
from the World Bank's public API, reviewing it in a table, and exporting it to Excel.

Data comes from the official World Bank REST API (`api.worldbank.org`) — the same data shown
on [databank.worldbank.org](https://databank.worldbank.org/) — not by scraping the website.

## Setup

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Run

```
.venv\Scripts\python.exe main.py
```

## Building a standalone .exe

To package the app as a single-file Windows executable (no Python install required to run it),
use [PyInstaller](https://pyinstaller.org/):

```
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller --onefile --windowed --name DataBankScraper main.py
```

The exe is written to `dist\DataBankScraper.exe`. `--windowed` suppresses the console window
since this is a Tkinter GUI app. PyInstaller also creates a `build\` folder and a
`DataBankScraper.spec` file alongside it — both are safe to delete and will be regenerated on
the next build.

`indicator_catalog_cache.json` and `indicators.json` are read/written relative to the exe's
working directory at runtime rather than bundled in, so they'll be (re)created next to wherever
the exe is run from.

## Usage

1. **Countries** — type to filter, select one or more (ctrl/shift-click for multiple).
2. **Years** — set a from/to range; the year list below it fills in and defaults to fully
   selected, but you can ctrl-click to pick specific non-contiguous years within that range.
3. **Indicators** — check which of your saved indicators to fetch. Use **Search all
   indicators...** to browse the World Bank's full indicator catalog (~29,500 indicators) by
   keyword and add picks to your saved list.
4. Click **Run** to fetch the data into the results table.
5. Click **Export to Excel** to save the current results as a `.xlsx` file.

## Configuring indicators

Your saved indicator list lives in `indicators.json` at the project root:

```json
[
  {"code": "NY.GDP.MKTP.CD", "label": "GDP (current US$)"}
]
```

Edit it directly, or use the in-app **Search all indicators...** picker (Add/remove there
writes back to this same file). Indicator codes can be looked up on the
[World Bank Indicators site](https://data.worldbank.org/indicator) if you'd rather find them
outside the app.

## Notes

- The World Bank API only accepts one indicator per request but multiple countries and a year
  range in one call, so the app makes one request per selected indicator (covering all chosen
  countries/years at once) rather than one request per country or per year.
- The full indicator catalog is cached locally to `indicator_catalog_cache.json` after first
  use; click **Refresh catalog** in the search window to re-fetch it.
