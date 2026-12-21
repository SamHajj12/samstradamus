"""Build a full-slate projection report from supplied schedule and ratings files.

Input schedule JSON shape:
{"source_name": [{"date":"YYYY-MM-DD","home_team":"...","away_team":"...",
"gender":"men","division":"D-I","status":"scheduled", ...}]}

This command does not fetch schedules, odds, or injuries. It records missing
team mappings instead of silently dropping games.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from game_projection import project_game
from schedule_reconcile import reconcile_schedules


def analyze_slate(
    source_rows: dict[str, list[dict[str, Any]]],
    ratings: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    reconciled = reconcile_schedules(source_rows, now=now)
    projected = []
    unprojected = []
    for game in reconciled["eligible_games"]:
        try:
            projection = project_game(game, ratings)
        except (KeyError, TypeError, ValueError) as exc:
            unprojected.append({
                "home_team": game["home_team"],
                "away_team": game["away_team"],
                "sources": game["sources"],
                "reason": str(exc),
            })
            continue
        projected.append({**game, **projection})
    return {
        "schema_version": 1,
        "date": reconciled["date"],
        "ratings_data_as_of": ratings.get("data_as_of"),
        "source_counts": reconciled["source_counts"],
        "schedule_observations": reconciled["observations"],
        "unique_games": reconciled["unique_games"],
        "eligible_games": len(reconciled["eligible_games"]),
        "projected_games": len(projected),
        "unprojected_games": unprojected,
        "schedule_conflicts": reconciled["conflicts"],
        "excluded": reconciled["excluded"],
        "coverage_warning": reconciled["coverage_warning"],
        "model_warning": (
            "Point projections are baseline estimates, not calibrated win "
            "probabilities or validated betting edges. Player availability is unknown."
        ),
        "games": projected,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schedule_json", type=Path)
    parser.add_argument("--ratings", type=Path, default=Path("data/cbb-team-ratings.json"))
    parser.add_argument("--output", type=Path, default=Path("data/slate-analysis.json"))
    args = parser.parse_args()
    schedule_payload = json.loads(args.schedule_json.read_text(encoding="utf-8"))
    if isinstance(schedule_payload, dict) and "rows" in schedule_payload:
        source_rows = {str(schedule_payload.get("source", "schedule_feed")): schedule_payload["rows"]}
    else:
        source_rows = schedule_payload
    ratings = json.loads(args.ratings.read_text(encoding="utf-8"))
    report = analyze_slate(source_rows, ratings, now=datetime.now(ZoneInfo("America/New_York")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "date": report["date"],
        "eligible_games": report["eligible_games"],
        "projected_games": report["projected_games"],
        "unprojected_games": len(report["unprojected_games"]),
        "output": str(args.output),
    }, indent=2))


if __name__ == "__main__":
    main()
