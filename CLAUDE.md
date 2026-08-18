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
  `_fetch_indicator_batch()` tries to fetch several indicators in one call; `fetch_data()` chunks
  indicators into batches, falls back per-indicator when a batch is rejected, and pivots the
  combined results into a `(Country, Year, ...)` pandas DataFrame.
- `app/countries.py` — fetches and in-memory-caches the country list (`get_countries()`),
  filtering out region/aggregate entries.
- `app/indicator_catalog.py` — fetches the full ~29,500-indicator World Bank catalog, caching it
  to `indicator_catalog_cache.json` on disk (`load_or_fetch_catalog()` / `refresh_catalog()`),
  with `search_indicators()` doing a substring match for the in-GUI browser.
- `app/config.py` — reads/writes `indicators.json`, the user's saved/selected indicator list.
- `app/gui.py` — the Tkinter UI (`App` main window + `IndicatorBrowser` modal). Network calls run
  in background `threading.Thread`s with results marshaled back to the main thread via
  `self.after(...)`, since Tkinter itself is not thread-safe.

### The API's indicator-batching constraint

Correction to a previous version of this file: `;`-joining indicator codes does work, but **only**
with an explicit `source=` query param, and only when every joined code belongs to that same World
Bank data source (e.g. `source=2` = "World Development Indicators", the source this app's catalog
and all its built-in indicators come from). Omit `source` (or mix codes from different sources
under one `source=` value) and the API rejects the whole request with a generic "Invalid value"
error — it does not partially succeed or say which code was the problem. Countries and the year
range (`2022:2024`) always combine freely regardless of indicator batching.

Because of this, `app/api.py` batches optimistically: `fetch_data()` chunks selected indicators
into groups of `MAX_INDICATORS_PER_BATCH`, and `_fetch_indicator_batch()` tries one `source=2`
call per chunk. If the API rejects a chunk (mixed/unknown sources), that chunk falls back to
`fetch_indicator()` calls, one per indicator — identical to the original one-call-per-indicator
behavior, so no indicator is ever silently dropped. In the common case (all-WDI indicators, which
is everything reachable from this app today) this collapses N indicator calls into 1.

If the API's behavior around this is ever in question, re-test directly with `requests` (not via a
summarizing fetch tool) — a prior version of this file asserted joined codes never work at all,
which was wrong; the missing piece was the `source` param.

### Data flow for a fetch

`indicators.json` (user's saved indicators) + GUI selections (countries, years) →
`app.api.fetch_data()` → pandas DataFrame → rendered into the `ttk.Treeview` results table →
optionally written to `.xlsx` via `DataFrame.to_excel()` on Export.
