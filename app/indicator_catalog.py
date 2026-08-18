"""Fetch, cache, and search the full World Bank indicator catalog (~29,500 indicators)."""

import json
from pathlib import Path

import requests

from app.api import BASE_URL, WorldBankAPIError

CACHE_FILE = Path(__file__).resolve().parent.parent / "indicator_catalog_cache.json"


def fetch_all_indicators() -> list[dict]:
    """Fetch the complete indicator catalog from the World Bank API (paginated)."""
    url = f"{BASE_URL}/indicator"
    params = {"format": "json", "per_page": 10000}

    response = requests.get(url, params=params, timeout=60)
    response.raise_for_status()
    data = response.json()

    if isinstance(data, dict) and "message" in data:
        raise WorldBankAPIError(data["message"])

    meta, records = data[0], data[1] or []
    pages = meta.get("pages", 1)

    all_records = list(records)
    for page in range(2, pages + 1):
        params["page"] = page
        response = requests.get(url, params=params, timeout=60)
        response.raise_for_status()
        _, more = response.json()
        if more:
            all_records.extend(more)

    return [
        {
            "code": rec["id"],
            "name": rec["name"],
            "topic": (rec["topics"][0].get("value") or "") if rec.get("topics") else "",
        }
        for rec in all_records
    ]


def load_or_fetch_catalog() -> list[dict]:
    """Load the catalog from local cache, fetching and caching it on first use."""
    if CACHE_FILE.exists():
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return refresh_catalog()


def refresh_catalog() -> list[dict]:
    """Force a re-fetch of the catalog from the API and update the local cache."""
    catalog = fetch_all_indicators()
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False)
    return catalog


def search_indicators(catalog: list[dict], query: str, limit: int = 200) -> list[dict]:
    """Match indicators whose code+name contain every whitespace-separated token in the query,
    each as a substring anywhere (e.g. "agri ar" matches "Agricultural area irrigated").
    """
    query = query.strip().lower()
    if not query:
        return catalog[:limit]
    tokens = query.split()

    matches = []
    for ind in catalog:
        haystack = f'{ind["code"]} {ind["name"]}'.lower()
        if all(token in haystack for token in tokens):
            matches.append((haystack, ind))

    matches.sort(key=lambda pair: (query not in pair[0], len(pair[1]["name"])))
    return [ind for _haystack, ind in matches[:limit]]
