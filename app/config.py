"""Load/save the user's predefined indicator list (indicators.json)."""

import json
from pathlib import Path

INDICATORS_FILE = Path(__file__).resolve().parent.parent / "indicators.json"


def load_indicators() -> list[dict]:
    if not INDICATORS_FILE.exists():
        return []
    with open(INDICATORS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_indicators(indicators: list[dict]) -> None:
    with open(INDICATORS_FILE, "w", encoding="utf-8") as f:
        json.dump(indicators, f, indent=2, ensure_ascii=False)


def add_indicators(new_indicators: list[dict]) -> list[dict]:
    """Merge new {code, label} entries into the saved list, skipping duplicate codes."""
    existing = load_indicators()
    existing_codes = {ind["code"] for ind in existing}
    for ind in new_indicators:
        if ind["code"] not in existing_codes:
            existing.append(ind)
            existing_codes.add(ind["code"])
    save_indicators(existing)
    return existing


def remove_indicator(code: str) -> list[dict]:
    existing = [ind for ind in load_indicators() if ind["code"] != code]
    save_indicators(existing)
    return existing
