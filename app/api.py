"""World Bank REST API client for fetching indicator data."""

import time

import requests
import pandas as pd

BASE_URL = "https://api.worldbank.org/v2"
MAX_RETRIES = 3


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


def fetch_data(country_codes: list[str], indicators: list[dict], years: list[int], on_progress=None) -> pd.DataFrame:
    """Fetch every selected indicator (one API call per indicator, covering all countries
    and the full year span at once) and pivot into a DataFrame.

    Columns: Country, Year, then one column per indicator label.

    If given, on_progress(done, total) is called after each indicator finishes, so callers
    can estimate remaining time from the average time per completed indicator.
    """
    year_set = set(years)
    year_start, year_end = min(years), max(years)

    rows = {}
    total = len(indicators)
    for i, ind in enumerate(indicators, start=1):
        records = fetch_indicator(ind["code"], country_codes, year_start, year_end)
        if on_progress:
            on_progress(i, total)
        for rec in records:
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
