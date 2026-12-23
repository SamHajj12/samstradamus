"""Evaluate archived baseline forecasts only against verified final results."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models"))
from backtest_metrics import evaluate_predictions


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
                # Conflicting final scores are never silently resolved.
                results[key] = {"conflict": True}
            elif key not in results:
                results[key] = game

    rows = []
    matched = 0
    conflicts = 0
    for path in sorted(forecast_dir.glob("*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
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
            rows.append({
                "captured_before_tip": game.get("captured_before_tip"),
                "predicted_home_points": game.get("projected_home_points"),
                "predicted_away_points": game.get("projected_away_points"),
                "actual_home_points": result.get("actual_home_points"),
                "actual_away_points": result.get("actual_away_points"),
                "date": key[0], "home_team": game.get("home_team"),
                "away_team": game.get("away_team"), "forecast_file": path.name,
            })
    evaluation = evaluate_predictions(rows)
    return {
        "schema_version": 1,
        "forecast_files": len(list(forecast_dir.glob("*.json"))),
        "result_files": len(list(result_dir.glob("*.json"))),
        "matched_forecast_result_pairs": matched,
        "conflicting_result_pairs_excluded": conflicts,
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
    args.output.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({
        "forecast_files": report["forecast_files"],
        "result_files": report["result_files"],
        "matched_forecast_result_pairs": report["matched_forecast_result_pairs"],
        "games_scored": report["evaluation"]["games_scored"],
        "metrics": report["evaluation"]["metrics"],
    }, indent=2))


if __name__ == "__main__":
    main()
