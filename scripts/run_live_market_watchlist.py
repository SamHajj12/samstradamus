"""Fetch The Odds Gap's capped NCAAB widgets and emit a derived research watchlist.

Raw quote values are processed in memory only. The public widget is limited to
10 games per market, so this script never claims full-slate market coverage.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models"))

from candidate_watchlist import build_projection_watchlist
from odds_gap_adapter import normalize_widget_quotes

WIDGET_URL = "https://theoddsgap.com/api/widget-data"
USER_AGENT = "Samstradamus/1.0 (personal model research)"


def fetch_widget(market: str) -> dict:
    response = requests.get(
        WIDGET_URL,
        params={"sport": "NCAAB", "market": market, "limit": 10},
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", type=Path, default=Path("data/todays-schedule.json"))
    parser.add_argument("--projections", type=Path, default=Path("data/daily-pipeline-report.json"))
    parser.add_argument("--output", type=Path, default=Path("data/market-watchlist-report.json"))
    parser.add_argument("--max-age-minutes", type=int, default=20)
    args = parser.parse_args()

    schedule_payload = json.loads(args.schedule.read_text(encoding="utf-8"))
    projection_payload = json.loads(args.projections.read_text(encoding="utf-8"))
    schedule_rows = schedule_payload.get("rows")
    projected_games = projection_payload.get("games")
    if not isinstance(schedule_rows, list) or not isinstance(projected_games, list):
        raise ValueError("schedule and projection inputs must each contain their expected arrays")

    now = datetime.now(timezone.utc)
    quote_rows = []
    market_coverage = {}
    for market in ("spread", "total"):
        payload = fetch_widget(market)
        normalized = normalize_widget_quotes(
            payload, market, schedule_rows, now=now,
            max_age_minutes=args.max_age_minutes,
        )
        market_coverage[market] = {
            key: normalized[key] for key in (
                "source_updated_at", "source_age_minutes", "widget_games",
                "schedule_games_matched", "unmatched_games",
                "invalid_quote_sides", "normalized_quote_sides",
                "fresh_quote_sides", "stale",
            )
        }
        for quote in normalized["quotes"]:
            event = next((
                row for row in schedule_rows
                if str(row.get("event_id", "")) == str(quote["event_id"])
            ), None)
            if event is None:
                continue
            quote_rows.append({
                "quote_id": f'{quote["event_id"]}:{market}:{quote["selection"]}:{quote["book"]}',
                "date": str(event.get("date", ""))[:10],
                "home_team": event.get("home_team"),
                "away_team": event.get("away_team"),
                "market_type": market,
                "selection": quote["selection"],
                "sportsbook": quote["book"],
                "line": quote["line"],
                "american_odds": quote["odds"],
                "captured_at_utc": quote["captured_at"],
            })
        # The raw quote collection goes out of scope after conversion; it is
        # never serialized, logged, uploaded, or committed.
        del normalized

    report = build_projection_watchlist(
        projected_games, quote_rows, now=now,
        max_age_minutes=args.max_age_minutes,
    )
    report.update({
        "source": "The Odds Gap public NCAAB widgets",
        "source_attribution": "The Odds Gap (https://theoddsgap.com/)",
        "market_coverage": market_coverage,
        "coverage_status": "PARTIAL_WIDGET_LIMIT_10",
        "full_slate_coverage_verified": False,
        "probability_model_used": False,
        "expected_value_calculated": False,
        "official_picks_created": False,
        "raw_odds_retained": False,
        "warning": (
            "Research-only projection gaps. The Odds Gap widget is capped at 10 games per market "
            "and reports best prices at a sportsbook-consensus line; coverage is not a complete "
            "full-slate board. No calibrated probabilities or expected value are used."
        ),
    })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "accepted_quotes": report["accepted_quotes"],
        "rejected_quotes": report["rejected_quotes"],
        "coverage_status": report["coverage_status"],
        "full_slate_coverage_verified": False,
        "official_picks_created": False,
        "raw_odds_retained": False,
        "output": str(args.output),
    }, indent=2))


if __name__ == "__main__":
    main()
