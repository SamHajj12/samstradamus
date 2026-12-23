"""Evaluate archived baseline forecasts only against verified final results."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models"))
from backtest_metrics import evaluate_predictions


def _capture_time(report: dict[str, Any]) -> datetime:
    value = report.get("generated_at_utc")
    if value:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    # Older snapshots cannot establish capture order from metadata.
    return datetime.min.replace(tzinfo=timezone.utc)


def evaluate_archive(forecast_dir: Path, result_dir: Path) -> dict[str, Any]:
    results: dict[tuple[str, str, str], dict[str, Any]] = {}
    for path in sorted(result_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for game in payload.get("games", []):
            key = (str(game.get("date", payload.get("date", "")))[:10],
                   str(game.get("home_team", "")).strip().casefold(),
                   str(game.get("away_team", "")).strip().casefold())
            if key in results and (
                results[key].get("actual_home_points") != game.get("actual_home_points")
                or results[key].get("actual_away_points") != game.get("actual_away_points")
            ):
                results[key] = {"conflict": True}
            elif key not in results:
                results[key] = game

    # Multiple daily snapshots should not give one game extra weight.
    # Score the latest snapshot for each game that was verified pregame.
    selected: dict[tuple[str, str, str], tuple[datetime, dict[str, Any]]] = {}
    matched = 0
    conflicts = 0
    unverified = 0
    matched_game_keys: set[tuple[str, str, str]] = set()
    forecast_files = sorted(forecast_dir.glob("*.json"))
    for path in forecast_files:
        report = json.loads(path.read_text(encoding="utf-8"))
        captured_at = _capture_time(report)
        for game in report.get("games", []):
            key = (str(report.get("date", game.get("date", "")))[:10],
                   str(game.get("home_team", "")).strip().casefold(),
                   str(game.get("away_team", "")).strip().casefold())
            result = results.get(key)
            if result is None:
                continue
            if result.get("conflict"):
                conflicts += 1
                continue
            matched += 1
            matched_game_keys.add(key)
            if game.get("captured_before_tip") is not True:
                unverified += 1
                continue
            row = {
                "captured_before_tip": game.get("captured_before_tip"),
                "predicted_home_points": game.get("projected_home_points"),
                "predicted_away_points": game.get("projected_away_points"),
                "actual_home_points": result.get("actual_home_points"),
                "actual_away_points": result.get("actual_away_points"),
                "date": key[0], "home_team": game.get("home_team"),
                "away_team": game.get("away_team"), "forecast_file": path.name,
            }
            previous = selected.get(key)
            if previous is None or captured_at >= previous[0]:
                selected[key] = (captured_at, row)

    evaluation = evaluate_predictions([entry[1] for entry in selected.values()])
    return {
        "schema_version": 1,
        "forecast_files": len(forecast_files),
        "result_files": len(list(result_dir.glob("*.json"))),
        "matched_forecast_result_pairs": matched,
        "unique_games_matched": len(matched_game_keys),
        "conflicting_result_pairs_excluded": conflicts,
        "unverified_forecast_pairs_excluded": unverified,
        "evaluation": evaluation,
        "warning": (
            "Descriptive baseline point-forecast metrics only. No calibrated win probabilities, "
            "sportsbook prices, market comparisons, or betting edges are evaluated."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast-dir", type=Path, default=Path("data/slate-history"))
    parser.add_argument("--result-dir", type=Path, default=Path("data/slate-results"))
    parser.add_argument("--output", type=Path, default=Path("data/slate-backtest-latest.json"))
    args = parser.parse_args()
    report = evaluate_archive(args.forecast_dir, args.result_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "forecast_files": report["forecast_files"],
        "result_files": report["result_files"],
        "matched_forecast_result_pairs": report["matched_forecast_result_pairs"],
        "unique_games_matched": report["unique_games_matched"],
        "unverified_forecast_pairs_excluded": report["unverified_forecast_pairs_excluded"],
        "games_scored": report["evaluation"]["games_scored"],
        "metrics": report["evaluation"]["metrics"],
    }, indent=2))


if __name__ == "__main__":
    main()
