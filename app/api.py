"""World Bank REST API client for fetching indicator data."""

import time

import requests
import pandas as pd

BASE_URL = "https://api.worldbank.org/v2"
MAX_RETRIES = 3
WDI_SOURCE_ID = 2  # "World Development Indicators" — the source the indicator catalog defaults to
MAX_INDICATORS_PER_BATCH = 20  # stay well under the API's ~60-indicator / URL-length ceiling


class WorldBankAPIError(Exception):
    pass


def _get(url: str, params: dict) -> list:
    last_exc = None
    for attempt in range(MAX_RETRIES):
        try:
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()
            break
        except (requests.exceptions.RequestException, ValueError) as exc:
            last_exc = exc
            if attempt < MAX_RETRIES - 1:
                time.sleep(1.5 * (attempt + 1))
    else:
        raise WorldBankAPIError(f"Request failed after {MAX_RETRIES} attempts: {last_exc}")

    if isinstance(data, dict) and "message" in data:
        raise WorldBankAPIError(data["message"])
    if isinstance(data, list) and data and isinstance(data[0], dict) and "message" in data[0]:
        raise WorldBankAPIError(data[0]["message"][0].get("value", "Unknown API error"))

    return data


def fetch_indicator(indicator_code: str, country_codes: list[str], year_start: int, year_end: int) -> list[dict]:
    """Fetch one indicator across all given countries and a year range in a single call.

    Note: the World Bank API only accepts a single indicator per request (no ';'-joining
    indicators, unlike countries), but multiple countries and a year range combine fine.
    """
    country_path = ";".join(country_codes)
    url = f"{BASE_URL}/country/{country_path}/indicator/{indicator_code}"
    params = {"date": f"{year_start}:{year_end}", "format": "json", "per_page": 1000}

    meta_and_data = _get(url, params)
    if len(meta_and_data) < 2 or not meta_and_data[1]:
        return []

    meta, records = meta_and_data[0], meta_and_data[1]
    pages = meta.get("pages", 1)

    all_records = list(records)
    for page in range(2, pages + 1):
        params["page"] = page
        _, more_records = _get(url, params)
        if more_records:
            all_records.extend(more_records)

    return all_records


def _fetch_indicator_batch(indicator_codes: list[str], country_codes: list[str],
                            year_start: int, year_end: int) -> dict[str, list[dict]] | None:
    """Try to fetch several indicators in one call by ';'-joining their codes.

    Only works when every code belongs to the same World Bank data source, so this always
    tries source=2 (World Development Indicators) — the source the indicator catalog and
    every built-in indicator come from. Returns None (batch not usable, caller should fall
    back to per-indicator calls) if the API rejects the combined codes for that source.
    """
    country_path = ";".join(country_codes)
    indicator_path = ";".join(indicator_codes)
    url = f"{BASE_URL}/country/{country_path}/indicator/{indicator_path}"
    params = {"date": f"{year_start}:{year_end}", "format": "json", "per_page": 1000, "source": WDI_SOURCE_ID}

    try:
        meta_and_data = _get(url, params)
    except WorldBankAPIError:
        return None

    by_code = {code: [] for code in indicator_codes}
    if len(meta_and_data) < 2 or not meta_and_data[1]:
        return by_code

    meta, records = meta_and_data[0], meta_and_data[1]
    pages = meta.get("pages", 1)

    all_records = list(records)
    for page in range(2, pages + 1):
        params["page"] = page
        _, more_records = _get(url, params)
        if more_records:
            all_records.extend(more_records)

    for rec in all_records:
        by_code.setdefault(rec["indicator"]["id"], []).append(rec)
    return by_code


def fetch_data(country_codes: list[str], indicators: list[dict], years: list[int], on_progress=None) -> pd.DataFrame:
    """Fetch the selected indicators (batched into as few API calls as possible, covering all
    countries and the full year span at once) and pivot the results into a DataFrame.

    Columns: Country, Year, then one column per indicator label.

    Indicators are attempted several at a time via one ';'-joined call (requires them all to
    share the WDI data source — true for everything in this app's catalog); a batch that the
    API rejects falls back to one call per indicator, so no indicator is ever silently dropped.

    If given, on_progress(done, total) is called as indicators finish, so callers can estimate
    remaining time from the average time per completed indicator.
    """
    year_set = set(years)
    year_start, year_end = min(years), max(years)

    rows = {}
    total = len(indicators)
    done = 0

    for i in range(0, len(indicators), MAX_INDICATORS_PER_BATCH):
        chunk = indicators[i:i + MAX_INDICATORS_PER_BATCH]
        by_code = None
        if len(chunk) > 1:
            by_code = _fetch_indicator_batch([ind["code"] for ind in chunk], country_codes, year_start, year_end)

        if by_code is None:
            by_code = {}
            for ind in chunk:
                by_code[ind["code"]] = fetch_indicator(ind["code"], country_codes, year_start, year_end)
                done += 1
                if on_progress:
                    on_progress(done, total)
        else:
            done += len(chunk)
            if on_progress:
                on_progress(done, total)

        for ind in chunk:
            for rec in by_code.get(ind["code"], []):
                if int(rec["date"]) not in year_set:
                    continue
                country_name = rec["country"]["value"]
                key = (country_name, rec["date"])
                if key not in rows:
                    rows[key] = {"Country": country_name, "Year": rec["date"]}
                rows[key][ind["label"]] = rec["value"]

    if not rows:
        columns = ["Country", "Year"] + [ind["label"] for ind in indicators]
        return pd.DataFrame(columns=columns)

    df = pd.DataFrame(list(rows.values()))
    ordered_columns = ["Country", "Year"] + [ind["label"] for ind in indicators]
    for col in ordered_columns:
        if col not in df.columns:
            df[col] = None
    df = df[ordered_columns]
    df = df.sort_values(["Country", "Year"]).reset_index(drop=True)
    return df
