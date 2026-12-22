#!/usr/bin/env python3
"""Fetch timestamped NCAAB spreads and totals from The Odds API V4."""
from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from odds_api_adapter import normalize_events

API_URL = "https://api.the-odds-api.com/v4/sports/basketball_ncaab/odds"
DEFAULT_BOOKMAKERS = "draftkings,fanduel,betmgm,caesars"


def eastern_day_window_utc(date: str) -> tuple[str, str]:
    day = datetime.strptime(date, "%Y-%m-%d").date()
    start_et = datetime.combine(day, time.min, tzinfo=ZoneInfo("America/New_York"))
    end_et = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ZoneInfo("America/New_York"))
    start = start_et.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    end = end_et.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return start, end


def fetch_quotes(
    date: str,
    api_key: str,
    *,
    session=requests,
    bookmakers: str = DEFAULT_BOOKMAKERS,
) -> dict:
    datetime.strptime(date, "%Y-%m-%d")
    if not api_key.strip():
        raise ValueError("THE_ODDS_API_KEY is required")
    start_utc, end_utc = eastern_day_window_utc(date)
    params = {
        "bookmakers": bookmakers,
        "markets": "spreads,totals",
        "oddsFormat": "american",
        "dateFormat": "iso",
        "commenceTimeFrom": start_utc,
        "commenceTimeTo": end_utc,
    }
    response = session.get(
        API_URL,
        params=params,
        headers={"x-api-key": api_key},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    now = datetime.now(timezone.utc)
    quotes = normalize_events(payload, retrieved_at=now)
    return {
        "provider": "The Odds API V4",
        "sport": "men's NCAA Division I basketball",
        "date_et": date,
        "retrieved_at_utc": now.isoformat().replace("+00:00", "Z"),
        "requested_bookmakers": [item.strip() for item in bookmakers.split(",") if item.strip()],
        "event_count": len(payload) if isinstance(payload, list) else 0,
        "quote_count": len(quotes),
        "credits_used": response.headers.get("x-requests-last"),
        "credits_remaining": response.headers.get("x-requests-remaining"),
        "quotes": quotes,
        "warning": (
            "Prices are market observations, not Samstradamus projections. "
            "The book/market update timestamp is retained as captured_at."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="Eastern slate date YYYY-MM-DD; defaults to today ET")
    parser.add_argument("--output", default="data/market-quotes.json")
    args = parser.parse_args()
    date = args.date or datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    api_key = os.environ.get("THE_ODDS_API_KEY", "")
    bookmakers = os.environ.get("THE_ODDS_API_BOOKMAKERS", DEFAULT_BOOKMAKERS)
    result = fetch_quotes(date, api_key, bookmakers=bookmakers)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        f"Fetched {result['event_count']} events and {result['quote_count']} validated "
        f"quotes for {date} ET."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
