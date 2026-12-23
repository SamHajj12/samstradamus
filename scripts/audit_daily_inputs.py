"""Audit schedule and ratings inputs before daily NCAA projections.

This is a diagnostic only: it never changes projections or creates picks.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import sys

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "models"
if str(MODELS_DIR) not in sys.path:
    sys.path.insert(0, str(MODELS_DIR))

from schedule_reconcile import canonical_team, reconcile_schedules


def _parse_aware(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _gate(status: str, detail: str, **counts: Any) -> dict[str, Any]:
    return {"status": status, "detail": detail, **counts}


def audit_inputs(
    schedule_payload: dict[str, Any],
    ratings: dict[str, Any],
    *,
    now: datetime | None = None,
    max_ratings_age_days: int = 3,
    max_source_age_hours: float = 24,
) -> dict[str, Any]:
    current = now or datetime.now(ZoneInfo("America/New_York"))
    if current.tzinfo is None:
        raise ValueError("now must include a timezone")
    current_utc = current.astimezone(timezone.utc)
    rows = schedule_payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("schedule payload must contain a rows array")
    source = str(schedule_payload.get("source") or "schedule_feed")
    reconciled = reconcile_schedules({source: rows}, now=current)

    rating_names = {
        canonical_team(item.get("team"))
        for item in ratings.get("teams", [])
        if isinstance(item, dict) and item.get("team")
    }
    missing_teams = []
    for game in reconciled["eligible_games"]:
        for side in ("home_team", "away_team"):
            team = game[side]
            if canonical_team(team) not in rating_names:
                missing_teams.append({"game": f"{game['away_team']} at {game['home_team']}", "team": team})
    missing_teams = sorted(missing_teams, key=lambda x: (x["game"], x["team"]))

    ratings_as_of = ratings.get("data_as_of")
    ratings_age_days = None
    ratings_issue = None
    try:
        rating_date = datetime.strptime(str(ratings_as_of), "%Y-%m-%d").date()
        ratings_age_days = (current.astimezone(ZoneInfo("America/New_York")).date() - rating_date).days
        if ratings_age_days < 0:
            ratings_issue = "Ratings snapshot date is in the future."
        elif ratings_age_days > max_ratings_age_days:
            ratings_issue = f"Ratings snapshot is {ratings_age_days} days old."
    except (TypeError, ValueError):
        ratings_issue = "Ratings data_as_of is missing or invalid."

    manifests = ratings.get("source_manifests")
    manifest_results = []
    required_manifests = ("schedule", "team_box", "team_ids")
    manifest_map = manifests if isinstance(manifests, dict) else {}
    for name in required_manifests:
        item = manifest_map.get(name)
        item = item if isinstance(item, dict) else {}
        stamp = _parse_aware(item.get("generated_at_utc"))
        age = None if stamp is None else (current_utc - stamp).total_seconds() / 3600
        if stamp is None:
            status = "UNKNOWN"
            detail = "Required source manifest is missing or has no timezone-aware generated_at_utc."
        elif age < 0:
            status = "BLOCKED"
            detail = "Source manifest timestamp is in the future."
        elif age > max_source_age_hours:
            status = "PARTIAL"
            detail = f"Source manifest is {age:.1f} hours old."
        else:
            status = "PASS"
            detail = "Source manifest timestamp is within freshness threshold."
        manifest_results.append({
            "source": name,
            "status": status,
            "age_hours": None if age is None else round(age, 2),
            "detail": detail,
        })
    for name in sorted(set(manifest_map) - set(required_manifests)):
        manifest_results.append({
            "source": name,
            "status": "INFO",
            "age_hours": None,
            "detail": "Additional source manifest not included in required freshness gate.",
        })

    tip_issues = []
    for game in reconciled["eligible_games"]:
        stamp = _parse_aware(game.get("tip_time_et"))
        if stamp is None:
            tip_issues.append({"game": f"{game['away_team']} at {game['home_team']}", "reason": "tip time missing, invalid, or timezone-free"})
        elif game["status"] == "in_progress":
            tip_issues.append({"game": f"{game['away_team']} at {game['home_team']}", "reason": "game already in progress"})
        elif stamp <= current_utc:
            tip_issues.append({"game": f"{game['away_team']} at {game['home_team']}", "reason": "scheduled status conflicts with a tip time that has already passed"})
    neutral_unknown = []
    for raw in rows:
        if isinstance(raw, dict) and raw.get("status") == "scheduled" and raw.get("neutral") not in (True, False):
            neutral_unknown.append(f"{raw.get('away_team', '?')} at {raw.get('home_team', '?')}")

    schedule_status = "PASS" if reconciled["eligible_games"] and not reconciled["conflicts"] else ("PARTIAL" if reconciled["eligible_games"] else "BLOCKED")
    if reconciled["conflicts"]:
        schedule_detail = "Schedule rows contain conflicting tip times or venues."
    elif reconciled["eligible_games"]:
        schedule_detail = "Eligible games reconciled; single-source coverage is not proof of a complete national slate."
    else:
        schedule_detail = "No eligible games were reconciled."

    gates = {
        "schedule_reconciliation": _gate(schedule_status, schedule_detail, eligible_games=len(reconciled["eligible_games"]), conflicts=len(reconciled["conflicts"])),
        "ratings_freshness": _gate("BLOCKED" if ratings_issue and ("future" in ratings_issue or "missing or invalid" in ratings_issue) else ("PARTIAL" if ratings_issue else "PASS"), ratings_issue or "Ratings snapshot date is within freshness threshold.", ratings_age_days=ratings_age_days),
        "team_rating_coverage": _gate("PASS" if not missing_teams else "BLOCKED", "Every scheduled team has a ratings row." if not missing_teams else "One or more scheduled teams lack ratings.", missing_team_count=len(missing_teams)),
        "source_manifest_freshness": _gate("BLOCKED" if any(x["status"] == "BLOCKED" for x in manifest_results) else ("PARTIAL" if any(x["status"] != "PASS" for x in manifest_results) else "PASS"), "Per-source timestamp checks.", sources_checked=len(manifest_results)),
        "pregame_tip_time_integrity": _gate("PASS" if not tip_issues else "PARTIAL", "All eligible games have future timezone-aware tips and are not marked in progress." if not tip_issues else "Some games cannot be certified as pregame.", affected_games=len(tip_issues)),
        "neutral_site_metadata": _gate("PASS" if not neutral_unknown else "UNKNOWN", "Neutral/home designation is explicitly supplied for scheduled rows." if not neutral_unknown else "Neutral-site metadata is absent; home-court treatment cannot be independently confirmed.", unknown_games=len(neutral_unknown)),
    }
    overall = "BLOCKED" if any(g["status"] == "BLOCKED" for g in gates.values()) else ("PARTIAL" if any(g["status"] != "PASS" for g in gates.values()) else "PASS")
    return {
        "schema_version": 1,
        "report_type": "daily_input_quality_audit",
        "date": current.astimezone(ZoneInfo("America/New_York")).date().isoformat(),
        "generated_at_utc": current_utc.isoformat(),
        "overall_status": overall,
        "thresholds": {"max_ratings_age_days": max_ratings_age_days, "max_source_age_hours": max_source_age_hours},
        "gates": gates,
        "ratings_data_as_of": ratings_as_of,
        "ratings_age_days": ratings_age_days,
        "missing_team_ratings": missing_teams,
        "source_manifests": manifest_results,
        "tip_time_issues": tip_issues,
        "neutral_site_unknown_games": neutral_unknown,
        "schedule_conflicts": reconciled["conflicts"],
        "schedule_exclusions": reconciled["excluded"],
        "eligible_games": len(reconciled["eligible_games"]),
        "warning": "This audit reports input quality only. PASS does not validate projection accuracy, probabilities, expected value, or betting profitability.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", type=Path, default=Path("data/todays-schedule.json"))
    parser.add_argument("--ratings", type=Path, default=Path("data/cbb-team-ratings.json"))
    parser.add_argument("--output", type=Path, default=Path("data/input-quality-audit.json"))
    args = parser.parse_args()
    report = audit_inputs(
        json.loads(args.schedule.read_text(encoding="utf-8")),
        json.loads(args.ratings.read_text(encoding="utf-8")),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"date": report["date"], "overall_status": report["overall_status"], "gates": {k: v["status"] for k, v in report["gates"].items()}, "output": str(args.output)}, indent=2))


if __name__ == "__main__":
    main()
