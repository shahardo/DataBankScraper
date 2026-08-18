"""Fetch the list of real countries (excluding aggregates/regions) from the World Bank API."""

import requests

from app.api import BASE_URL, WorldBankAPIError

_cache: list[dict] | None = None


def get_countries() -> list[dict]:
    """Return [{"code": iso3code, "name": name}, ...] sorted by name, cached in-memory."""
    global _cache
    if _cache is not None:
        return _cache

    url = f"{BASE_URL}/country/all"
    params = {"format": "json", "per_page": 400}
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    data = response.json()

    if isinstance(data, dict) and "message" in data:
        raise WorldBankAPIError(data["message"])

    meta, records = data[0], data[1] or []
    pages = meta.get("pages", 1)

    all_records = list(records)
    for page in range(2, pages + 1):
        params["page"] = page
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        _, more = response.json()
        if more:
            all_records.extend(more)

    countries = [
        {"code": rec["id"], "name": rec["name"]}
        for rec in all_records
        if rec.get("region", {}).get("id") != "NA"
    ]
    countries.sort(key=lambda c: c["name"])

    _cache = countries
    return _cache
