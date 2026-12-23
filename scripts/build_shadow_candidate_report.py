"""Build a non-actionable daily shadow report from pipeline and quote diagnostics.

This report preserves projection-gap observations for later outcome evaluation.
It does not select bets, estimate probabilities, calculate expected value, or
write to an official picks ledger.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def build_shadow_report(
    pipeline: dict[str, Any],
    watchlist: dict[str, Any] | None,
) -> dict[str, Any]:
    watchlist = watchlist or {}
    gates = pipeline.get("gates") or {}
    required_gates = (
        "schedule_reconciled",
        "ratings_validated",
        "projections_completed",
        "spread_quotes_matched",
        "total_quotes_matched",
        "injury_scan_completed",
        "probabilities_calibrated",
    )
    blockers = [
        {"gate": name, "status": (gates.get(name) or {}).get("status", "MISSING"),
         "detail": (gates.get(name) or {}).get("detail", "Gate result was not supplied.")}
        for name in required_gates
        if (gates.get(name) or {}).get("status") != "PASS"
    ]

    observations = []
    for candidate in watchlist.get("candidates", []):
        observations.append({
            **candidate,
            "evaluation_status": "SHADOW_ONLY_NOT_ACTIONABLE",
            "official_pick": False,
            "probability_available": False,
            "expected_value_available": False,
        })

    return {
        "schema_version": 1,
        "report_type": "daily_shadow_candidate_observations",
        "date": pipeline.get("date"),
        "generated_at_utc": pipeline.get("generated_at_utc"),
        "pipeline_report_type": pipeline.get("report_type"),
        "model_status": "baseline_unvalidated",
        "candidate_observations": observations,
        "observation_count": len(observations),
        "market_coverage_status": watchlist.get("coverage_status", "UNAVAILABLE"),
        "market_source": watchlist.get("source"),
        "market_snapshot_timestamp": {
            market: details.get("source_updated_at")
            for market, details in (watchlist.get("market_coverage") or {}).items()
        },
        "release_blockers": blockers,
        "shadow_only": True,
        "ranking_is_actionable": False,
        "probabilities_calibrated": False,
        "expected_value_calculated": False,
        "official_picks_created": False,
        "ledger_written": False,
        "warning": (
            "These are shadow observations of point-projection gaps, not betting "
            "recommendations. They must not be published as picks or used as "
            "validated edges. Evaluate only after matching to verified final outcomes."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline", type=Path, default=Path("data/daily-pipeline-report.json"))
    parser.add_argument("--watchlist", type=Path, default=Path("data/market-watchlist-report.json"))
    parser.add_argument("--output", type=Path, default=Path("data/shadow-candidate-report.json"))
    args = parser.parse_args()
    pipeline = json.loads(args.pipeline.read_text(encoding="utf-8"))
    watchlist = json.loads(args.watchlist.read_text(encoding="utf-8")) if args.watchlist.exists() else None
    report = build_shadow_report(pipeline, watchlist)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({
        "date": report["date"],
        "observation_count": report["observation_count"],
        "market_coverage_status": report["market_coverage_status"],
        "release_blocker_count": len(report["release_blockers"]),
        "official_picks_created": False,
        "output": str(args.output),
    }, indent=2))


if __name__ == "__main__":
    main()
