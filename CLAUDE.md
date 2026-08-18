# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Setup (Windows):
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Run the app:
```
.venv\Scripts\python.exe main.py
```

There is no test suite, linter, or build step in this project. Verify changes by exercising the
relevant module directly, e.g.:
```
.venv\Scripts\python.exe -c "from app.api import fetch_data; from app.config import load_indicators; print(fetch_data(['ISR'], load_indicators(), [2024]))"
```

## Architecture

Tkinter desktop app that fetches country/economic indicator data from the World Bank's public
REST API (`api.worldbank.org`), not by scraping the DataBank website — the API returns the same
data as clean JSON with no auth required.

- `main.py` — entry point, launches `app.gui.App`.
- `app/api.py` — World Bank API client. `fetch_indicator()` makes one HTTP call per indicator;
  `fetch_data()` loops indicators and pivots the combined results into a `(Country, Year, ...)`
  pandas DataFrame.
- `app/countries.py` — fetches and in-memory-caches the country list (`get_countries()`),
  filtering out region/aggregate entries.
- `app/indicator_catalog.py` — fetches the full ~29,500-indicator World Bank catalog, caching it
  to `indicator_catalog_cache.json` on disk (`load_or_fetch_catalog()` / `refresh_catalog()`),
  with `search_indicators()` doing a substring match for the in-GUI browser.
- `app/config.py` — reads/writes `indicators.json`, the user's saved/selected indicator list.
- `app/gui.py` — the Tkinter UI (`App` main window + `IndicatorBrowser` modal). Network calls run
  in background `threading.Thread`s with results marshaled back to the main thread via
  `self.after(...)`, since Tkinter itself is not thread-safe.

### The API's one-indicator-per-call constraint

This is the load-bearing fact behind `app/api.py`'s design: the World Bank API accepts only a
**single indicator per request** — `;`-joining indicator codes fails even for two codes. It does,
however, accept multiple `;`-joined **countries** and a **year range** (`2022:2024`) combined with
that one indicator. Because of this, `fetch_data()` loops once per selected indicator (not per
country or per year), and each call covers all selected countries and the full year span at once,
filtering client-side to the exact years requested. Do not "optimize" this into combining
indicators in one call — it doesn't work against the real API, only worth re-testing directly with
`requests` (not via a summarizing fetch tool) if the API's behavior is ever in question.

### Data flow for a fetch

`indicators.json` (user's saved indicators) + GUI selections (countries, years) →
`app.api.fetch_data()` → pandas DataFrame → rendered into the `ttk.Treeview` results table →
optionally written to `.xlsx` via `DataFrame.to_excel()` on Export.
