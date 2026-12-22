#!/usr/bin/env python3
"""Fetch NCAAB main spread/total prices from TheRundown V2."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from therundown_adapter import normalize_events

API_BASE = "https://therundown.io/api/v2"
SPORT_ID = 5
DEFAULT_AFFILIATES = "19,23,22"  # DraftKings, FanDuel, BetMGM on free tier


def eastern_offset_minutes(moment: datetime) -> int:
    offset = moment.astimezone(ZoneInfo("America/New_York")).utcoffset()
    if offset is None:
        raise ValueError("Could not determine Eastern UTC offset")
    return int(abs(offset.total_seconds()) // 60)


def fetch_quotes(date: str, api_key: str, *, session=requests, affiliates: str = DEFAULT_AFFILIATES) -> dict:
    parsed_date = datetime.strptime(date, "%Y-%m-%d").date()
    if not api_key.strip():
        raise ValueError("THERUNDOWN_API_KEY is required")
    now = datetime.now(timezone.utc)
    # Use the UTC offset applicable to the requested Eastern calendar date.
    local_midday = datetime(parsed_date.year, parsed_date.month, parsed_date.day,
                            12, 0, tzinfo=ZoneInfo("America/New_York"))
    params = {
        "market_ids": "2,3",
        "affiliate_ids": affiliates,
        "main_line": "true",
        "hide_closed": "true",
        "offset": str(eastern_offset_minutes(local_midday)),
    }
    response = session.get(
        f"{API_BASE}/sports/{SPORT_ID}/events/{date}",
        params=params,
        headers={"X-TheRundown-Key": api_key},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    quotes = normalize_events(payload, retrieved_at=now)
    events = payload.get("events") if isinstance(payload, dict) else None
    return {
        "provider": "TheRundown V2",
        "sport": "men's NCAA Division I basketball",
        "date_et": date,
        "retrieved_at_utc": now.isoformat().replace("+00:00", "Z"),
        "requested_affiliate_ids": [item.strip() for item in affiliates.split(",") if item.strip()],
        "event_count": len(events or []),
        "quote_count": len(quotes),
        "quotes": quotes,
        "warning": (
            "Provider prices are observations, not Samstradamus projections. "
            "Book updated_at timestamps are retained as captured_at."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="Eastern slate date YYYY-MM-DD; defaults to today ET")
    parser.add_argument("--output", default="data/market-quotes.json")
    args = parser.parse_args()
    date = args.date or datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    api_key = os.environ.get("THERUNDOWN_API_KEY", "")
    affiliates = os.environ.get("THERUNDOWN_AFFILIATE_IDS", DEFAULT_AFFILIATES)
    result = fetch_quotes(date, api_key, affiliates=affiliates)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {result['quote_count']} validated quotes for {result['event_count']} events to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
