"""Create a research-only market-line watchlist from supplied exact quotes."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from models.candidate_watchlist import build_projection_watchlist


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=Path, default=Path("data/daily-pipeline-report.json"))
    parser.add_argument("--quotes", type=Path, required=True,
                        help="JSON object containing a quotes array; exact source lines and timestamps required")
    parser.add_argument("--output", type=Path, default=Path("data/market-watchlist-report.json"))
    parser.add_argument("--max-age-minutes", type=int, default=30)
    args = parser.parse_args()

    game_report = json.loads(args.games.read_text(encoding="utf-8"))
    quote_payload = json.loads(args.quotes.read_text(encoding="utf-8"))
    games = game_report.get("games")
    quotes = quote_payload.get("quotes")
    if not isinstance(games, list):
        raise ValueError("games report must contain a games array")
    if not isinstance(quotes, list):
        raise ValueError("quote file must contain a quotes array")

    report = build_projection_watchlist(
        games, quotes, now=datetime.now(timezone.utc),
        max_age_minutes=args.max_age_minutes,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "accepted_quotes": report["accepted_quotes"],
        "rejected_quotes": report["rejected_quotes"],
        "output": str(args.output),
        "official_picks_created": False,
        "expected_value_calculated": False,
    }, indent=2))


if __name__ == "__main__":
    main()
