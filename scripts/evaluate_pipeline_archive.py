"""Evaluate integrated daily-pipeline point projections against verified final scores.

Only timestamped pipeline-history snapshots explicitly verified as captured
before tip are scored. The evaluator never reconstructs historical projections.
"""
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
from schedule_reconcile import canonical_team


def _game_key(date: Any, home: Any, away: Any) -> tuple[str, str, str]:
    return (
        str(date or "")[:10],
        canonical_team(str(home or "")),
        canonical_team(str(away or "")),
    )


def _capture_time(report: dict[str, Any]) -> datetime:
    value = report.get("generated_at_utc")
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _verified_pregame_capture(game: dict[str, Any]) -> tuple[bool, datetime | None]:
    """Independently verify capture and tip timestamps; do not trust a boolean alone."""
    if game.get("captured_before_tip") is not True:
        return False, None
    captured_value = game.get("captured_at_utc")
    tip_value = game.get("tip_time_et")
    if not captured_value or not tip_value:
        return False, None
    try:
        captured = datetime.fromisoformat(str(captured_value).replace("Z", "+00:00"))
        tip = datetime.fromisoformat(str(tip_value).replace("Z", "+00:00"))
    except ValueError:
        return False, None
    if captured.tzinfo is None or tip.tzinfo is None:
        return False, None
    captured_utc = captured.astimezone(timezone.utc)
    tip_utc = tip.astimezone(timezone.utc)
    if captured_utc >= tip_utc:
        return False, None
    return True, captured_utc


def evaluate_pipeline_archive(
    forecast_dir: Path,
    result_dir: Path,
) -> dict[str, Any]:
    results: dict[tuple[str, str, str], dict[str, Any]] = {}
    result_files = sorted(result_dir.glob("*.json"))
    conflicting_result_keys: set[tuple[str, str, str]] = set()
    for path in result_files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for game in payload.get("games", []):
            key = _game_key(
                game.get("date", payload.get("date")),
                game.get("home_team"),
                game.get("away_team"),
            )
            if not all(key):
                continue
            previous = results.get(key)
            if previous is not None and (
                previous.get("actual_home_points") != game.get("actual_home_points")
                or previous.get("actual_away_points") != game.get("actual_away_points")
            ):
                conflicting_result_keys.add(key)
            else:
                results[key] = game

    selected: dict[
        tuple[str, str, str],
        tuple[datetime, dict[str, Any]],
    ] = {}
    forecast_files = sorted(forecast_dir.glob("*.json"))
    matched_pairs = 0
    unverified_pairs = 0
    conflict_pairs = 0
    invalid_projection_pairs = 0
    for path in forecast_files:
        report = json.loads(path.read_text(encoding="utf-8"))
        captured_at = _capture_time(report)
        for game in report.get("games", []):
            key = _game_key(
                report.get("date", game.get("date")),
                game.get("home_team"),
                game.get("away_team"),
            )
            if not all(key) or key not in results:
                continue
            matched_pairs += 1
            if key in conflicting_result_keys:
                conflict_pairs += 1
                continue
            verified_pregame, game_capture_time = _verified_pregame_capture(game)
            if not verified_pregame:
                unverified_pairs += 1
                continue
            if game.get("projected_home_points") is None or game.get("projected_away_points") is None:
                invalid_projection_pairs += 1
                continue
            row = {
                "date": key[0],
                "home_team": game.get("home_team"),
                "away_team": game.get("away_team"),
                "captured_before_tip": True,
                "captured_at_utc": game.get("captured_at_utc"),
                "predicted_home_points": game.get("projected_home_points"),
                "predicted_away_points": game.get("projected_away_points"),
                "actual_home_points": results[key].get("actual_home_points"),
                "actual_away_points": results[key].get("actual_away_points"),
                "ratings_data_as_of": game.get("ratings_data_as_of"),
                "forecast_file": path.name,
            }
            previous = selected.get(key)
            if previous is None or game_capture_time > previous[0]:
                selected[key] = (game_capture_time, row)

    scored_rows = [item[1] for item in selected.values()]
    evaluation = evaluate_predictions(scored_rows)
    return {
        "schema_version": 1,
        "report_type": "integrated_pipeline_historical_evaluation",
        "forecast_files": len(forecast_files),
        "result_files": len(result_files),
        "matched_forecast_result_pairs": matched_pairs,
        "unique_games_with_final_results": len({
            key for key in results if key not in conflicting_result_keys
        }),
        "unique_verified_pregame_games_scored": len(selected),
        "conflicting_result_games_excluded": len(conflicting_result_keys),
        "conflicting_result_pairs_excluded": conflict_pairs,
        "unverified_or_post_tip_pairs_excluded": unverified_pairs,
        "missing_projection_pairs_excluded": invalid_projection_pairs,
        "evaluation": evaluation,
        "probability_metrics": None,
        "expected_value_metrics": None,
        "warning": (
            "Descriptive point-projection metrics only. This report does not "
            "evaluate calibrated win probabilities, sportsbook prices, betting "
            "returns, or expected value. No pregame snapshot means no score."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--forecast-dir", type=Path, default=Path("data/pipeline-history")
    )
    parser.add_argument(
        "--result-dir", type=Path, default=Path("data/slate-results")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/pipeline-backtest-latest.json")
    )
    args = parser.parse_args()
    report = evaluate_pipeline_archive(args.forecast_dir, args.result_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "forecast_files": report["forecast_files"],
        "result_files": report["result_files"],
        "matched_forecast_result_pairs": report["matched_forecast_result_pairs"],
        "unique_verified_pregame_games_scored": report["unique_verified_pregame_games_scored"],
        "metrics": report["evaluation"]["metrics"],
    }, indent=2))


if __name__ == "__main__":
    main()
