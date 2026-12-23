"""Build a stage-gated daily NCAA slate report without overstating readiness.

This orchestrator consumes the existing schedule and ratings artifacts. It
projects eligible games in deterministic batches of at most ten. Market quotes,
injury data, calibrated probabilities, ledger writes, and publication are
explicitly blocked until dedicated verified inputs and integrations exist.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "models"
SCRIPTS_DIR = ROOT / "scripts"
import sys
if str(MODELS_DIR) not in sys.path:
    sys.path.insert(0, str(MODELS_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from game_projection import project_game
from schedule_reconcile import reconcile_schedules
from audit_daily_inputs import audit_inputs


def _gate(status: str, detail: str, **counts: Any) -> dict[str, Any]:
    return {"status": status, "detail": detail, **counts}


def build_pipeline_report(
    schedule_payload: dict[str, Any],
    ratings: dict[str, Any],
    *,
    now: datetime | None = None,
    batch_size: int = 10,
) -> dict[str, Any]:
    if not 1 <= batch_size <= 10:
        raise ValueError("batch_size must be between 1 and 10")
    current = now or datetime.now(ZoneInfo("America/New_York"))
    if current.tzinfo is None:
        raise ValueError("now must include a timezone")

    rows = schedule_payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("schedule payload must contain a rows array")
    source = str(schedule_payload.get("source") or "schedule_feed")
    reconciled = reconcile_schedules({source: rows}, now=current)

    as_of = ratings.get("data_as_of")
    ratings_age_days = None
    ratings_problem = None
    if not as_of:
        ratings_problem = "Ratings data_as_of is missing."
    else:
        try:
            rating_date = datetime.fromisoformat(str(as_of)[:10]).date()
            ratings_age_days = (current.date() - rating_date).days
            if ratings_age_days < 0:
                ratings_problem = "Ratings snapshot date is in the future."
            elif ratings_age_days > 3:
                ratings_problem = f"Ratings snapshot is {ratings_age_days} days old."
        except ValueError:
            ratings_problem = "Ratings data_as_of is invalid."

    eligible = reconciled["eligible_games"]
    projected: list[dict[str, Any]] = []
    unprojected: list[dict[str, Any]] = []
    batches = []
    for offset in range(0, len(eligible), batch_size):
        batch = eligible[offset:offset + batch_size]
        batch_projected = 0
        for game in batch:
            try:
                projection = project_game(game, ratings)
                captured_before_tip = None
                capture_status = "tip_time_missing"
                tip_time = game.get("tip_time_et")
                if game.get("status") == "in_progress":
                    captured_before_tip = False
                    capture_status = "already_in_progress"
                elif tip_time:
                    try:
                        parsed_tip = datetime.fromisoformat(str(tip_time).replace("Z", "+00:00"))
                        if parsed_tip.tzinfo is None:
                            capture_status = "tip_time_timezone_missing"
                        else:
                            captured_before_tip = (
                                current.astimezone(timezone.utc)
                                < parsed_tip.astimezone(timezone.utc)
                            )
                            capture_status = (
                                "verified_pregame" if captured_before_tip else "at_or_after_tip"
                            )
                    except ValueError:
                        capture_status = "tip_time_invalid"
                projected.append({
                    **game,
                    **projection,
                    "captured_at_utc": current.astimezone(timezone.utc).isoformat(),
                    "captured_before_tip": captured_before_tip,
                    "capture_status": capture_status,
                })
                batch_projected += 1
            except (KeyError, TypeError, ValueError) as exc:
                unprojected.append({
                    "home_team": game.get("home_team"),
                    "away_team": game.get("away_team"),
                    "reason": str(exc),
                })
        batches.append({
            "batch": len(batches) + 1,
            "games": len(batch),
            "projected": batch_projected,
            "unprojected": len(batch) - batch_projected,
        })

    input_quality = audit_inputs(schedule_payload, ratings, now=current)
    input_quality_status = input_quality["overall_status"]

    coverage = schedule_payload.get("coverage_status")
    if not rows or not eligible:
        schedule_gate = _gate("BLOCKED", "No eligible current-date D-I games were reconciled.",
                              source_rows=len(rows), eligible_games=len(eligible))
    elif coverage == "current_scoreboard_rows_present":
        schedule_gate = _gate("PASS", "Current scoreboard rows are present; this is not proof of exhaustive national coverage.",
                              source_rows=len(rows), eligible_games=len(eligible))
    else:
        schedule_gate = _gate("PARTIAL", f"Schedule coverage status: {coverage or 'not supplied'}.",
                              source_rows=len(rows), eligible_games=len(eligible))

    if ratings_problem:
        ratings_gate = _gate("PARTIAL", ratings_problem, ratings_age_days=ratings_age_days)
    else:
        ratings_gate = _gate("PASS", "Ratings snapshot date is present and no more than three days old.",
                             ratings_age_days=ratings_age_days)

    if not eligible:
        projection_gate = _gate("BLOCKED", "No eligible games were available to project.",
                                projected_games=0, eligible_games=0)
    elif len(projected) == len(eligible) and ratings_problem is None:
        projection_gate = _gate("PASS", "Every eligible game projected using a fresh dated ratings snapshot.",
                                projected_games=len(projected), eligible_games=len(eligible))
    elif projected:
        projection_gate = _gate("PARTIAL", "Some projections completed, or ratings freshness needs review.",
                                projected_games=len(projected), eligible_games=len(eligible),
                                unprojected_games=len(unprojected))
    else:
        projection_gate = _gate("BLOCKED", "No eligible games could be projected.",
                                projected_games=0, eligible_games=len(eligible),
                                unprojected_games=len(unprojected))

    gates = {
        "input_quality": _gate(input_quality_status, "Combined schedule, ratings, source-manifest, tip-time, and neutral-site input audit. See input_quality for gate-level findings."),
        "schedule_reconciled": schedule_gate,
        "ratings_validated": ratings_gate,
        "projections_completed": projection_gate,
        "spread_quotes_matched": _gate("BLOCKED", "No complete exact sportsbook board is connected. The live Odds Gap widget watchlist is capped at ten games per market and provides best prices at a sportsbook-consensus line, so it is partial diagnostics only."),
        "total_quotes_matched": _gate("BLOCKED", "No exact, full-slate sportsbook quote input is connected. Consensus-line coverage diagnostics are not candidate prices."),
        "injury_scan_completed": _gate("BLOCKED", "No verified player-availability source is connected; availability remains unknown."),
        "probabilities_calibrated": _gate("BLOCKED", "No verified chronological pregame probability/outcome archive is available. The calibration evaluator exists, but it must pass minimum-sample and out-of-sample metric gates before probabilities are released."),
        "candidates_ranked": _gate("BLOCKED", "Ranking requires exact eligible prices, verified player availability, and released out-of-sample calibrated probabilities; point projections alone are insufficient."),
        "ledger_checked": _gate("BLOCKED", "No candidate can reach ledger review until the pricing and probability gates pass."),
        "publication_verified": _gate("BLOCKED", "No official selections were created or published by this pipeline."),
    }

    return {
        "schema_version": 1,
        "report_type": "integrated_daily_pipeline_diagnostic",
        "date": current.astimezone(ZoneInfo("America/New_York")).date().isoformat(),
        "generated_at_utc": current.astimezone(timezone.utc).isoformat(),
        "schedule_source": source,
        "schedule_coverage_status": coverage,
        "ratings_data_as_of": as_of,
        "ratings_age_days": ratings_age_days,
        "source_counts": reconciled["source_counts"],
        "schedule_observations": reconciled["observations"],
        "unique_games": reconciled["unique_games"],
        "eligible_games": len(eligible),
        "projected_games": len(projected),
        "unprojected_games": unprojected,
        "schedule_conflicts": reconciled["conflicts"],
        "excluded": reconciled["excluded"],
        "coverage_warning": reconciled["coverage_warning"],
        "batch_size": batch_size,
        "batches": batches,
        "games": projected,
        "input_quality": input_quality,
        "projection_scope": "Research-only point projections. Input-quality findings are surfaced separately and do not certify betting readiness or silently suppress diagnostic projections.",
        "gates": gates,
        "official_picks_created": False,
        "raw_odds_retained": False,
        "model_warning": "These are unvalidated baseline point projections, not calibrated win probabilities or validated betting edges. Exact full-slate sportsbook prices, verified player availability, and a passing chronological probability-calibration archive are not yet available.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", type=Path, default=Path("data/todays-schedule.json"))
    parser.add_argument("--ratings", type=Path, default=Path("data/cbb-team-ratings.json"))
    parser.add_argument("--output", type=Path, default=Path("data/daily-pipeline-report.json"))
    parser.add_argument("--batch-size", type=int, default=10)
    args = parser.parse_args()
    schedule = json.loads(args.schedule.read_text(encoding="utf-8"))
    ratings = json.loads(args.ratings.read_text(encoding="utf-8"))
    report = build_pipeline_report(schedule, ratings, batch_size=args.batch_size)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "date": report["date"],
        "eligible_games": report["eligible_games"],
        "projected_games": report["projected_games"],
        "unprojected_games": len(report["unprojected_games"]),
        "batch_count": len(report["batches"]),
        "output": str(args.output),
        "official_picks_created": False,
    }, indent=2))


if __name__ == "__main__":
    main()
