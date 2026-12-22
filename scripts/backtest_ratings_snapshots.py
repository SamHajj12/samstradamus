#!/usr/bin/env python3
"""Walk-forward evaluation using only ratings snapshots committed before each game date.

This is projection validation, not betting validation: no sportsbook lines,
market probabilities, or picks are used.
"""
from __future__ import annotations
import argparse
import io
import json
import subprocess
from collections import Counter
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "models"))
BASE = "https://raw.githubusercontent.com/sportsdataverse/ncaa-mbb-hoops-data/main/mbb"
ET = ZoneInfo("America/New_York")
USER_AGENT = "Samstradamus-walk-forward-backtest/1.0"


def _parse_timestamp(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _date_string(value):
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    if getattr(parsed, "tzinfo", None) is not None:
        parsed = parsed.tz_convert("America/New_York")
    return parsed.date().isoformat()


def select_pregame_snapshot(snapshots, game_date):
    """Latest snapshot whose data cutoff and generation date precede game date."""
    target = date.fromisoformat(str(game_date)[:10])
    eligible = []
    for item in snapshots:
        ratings = item["ratings"]
        data_as_of = ratings.get("data_as_of")
        generated = item["generated_at"].astimezone(ET).date()
        if not data_as_of or str(data_as_of)[:10] >= target.isoformat():
            continue
        if generated >= target:
            continue
        eligible.append(item)
    return max(eligible, key=lambda x: x["generated_at"]) if eligible else None


def load_rating_snapshots():
    output = subprocess.run(
        ["git", "log", "--format=%H", "--", "data/cbb-team-ratings.json"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout
    snapshots = []
    for sha in output.splitlines():
        try:
            raw = subprocess.run(
                ["git", "show", f"{sha}:data/cbb-team-ratings.json"],
                cwd=ROOT, check=True, capture_output=True, text=True,
            ).stdout
            ratings = json.loads(raw)
            generated = _parse_timestamp(ratings["generated_at_utc"])
            snapshots.append({"sha": sha, "generated_at": generated, "ratings": ratings})
        except (subprocess.CalledProcessError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue
    return snapshots


def fetch_parquet(path):
    response = requests.get(
        f"{BASE}/{path}", headers={"User-Agent": USER_AGENT}, timeout=90
    )
    response.raise_for_status()
    if not response.content:
        raise RuntimeError(f"Empty SportsDataverse response: {path}")
    return pd.read_parquet(io.BytesIO(response.content), engine="pyarrow")


def _metric_block(rows):
    if not rows:
        return None
    total_errors = [r["predicted_total"] - r["actual_total"] for r in rows]
    margin_errors = [r["predicted_margin"] - r["actual_margin"] for r in rows]
    return {
        "games": len(rows),
        "total_mae_points": round(float(np.mean(np.abs(total_errors))), 3),
        "total_bias_points": round(float(np.mean(total_errors)), 3),
        "spread_margin_mae_points": round(float(np.mean(np.abs(margin_errors))), 3),
        "home_margin_bias_points": round(float(np.mean(margin_errors)), 3),
    }


def build_backtest(season, snapshots=None):
    snapshots = snapshots if snapshots is not None else load_rating_snapshots()
    if not snapshots:
        raise RuntimeError("No historical data/cbb-team-ratings.json snapshots in git history")

    teams = fetch_parquet(f"team_ids/parquet/ncaa_mbb_team_ids_{season}.parquet")
    schedule = fetch_parquet(f"schedule/parquet/ncaa_mbb_schedule_{season}.parquet")
    games = fetch_parquet(f"team_box/parquet/ncaa_mbb_team_box_{season}.parquet")
    for frame, required, name in (
        (teams, {"id", "team", "season"}, "team_ids"),
        (schedule, {"contest_id", "game_date"}, "schedule"),
        (games, {"contest_id", "team_ncaa_team_id", "home_ncaa_team_id",
                 "away_ncaa_team_id", "pts"}, "team_box"),
    ):
        missing = required - set(frame.columns)
        if missing:
            raise RuntimeError(f"{name} schema missing columns: {sorted(missing)}")

    teams = teams[teams["season"].astype(str).str.contains(str(season), regex=False)].copy()
    teams["id"] = teams["id"].astype(str).str.strip()
    teams = teams.drop_duplicates("id")
    names = dict(zip(teams["id"], teams["team"].astype(str)))
    d1_ids = set(names)

    for col in ("contest_id", "team_ncaa_team_id", "home_ncaa_team_id", "away_ncaa_team_id"):
        games[col] = games[col].astype(str).str.strip()
    games["pts"] = pd.to_numeric(games["pts"], errors="coerce")
    games = games[
        games["team_ncaa_team_id"].isin(d1_ids)
        & games["home_ncaa_team_id"].isin(d1_ids)
        & games["away_ncaa_team_id"].isin(d1_ids)
        & games["pts"].notna()
    ].copy()

    schedule = schedule[["contest_id", "game_date"] + [
        c for c in ("neutral_site", "neutral", "venue", "venue_name") if c in schedule.columns
    ]].copy()
    schedule["contest_id"] = schedule["contest_id"].astype(str).str.strip()
    schedule["game_date_et"] = schedule["game_date"].map(_date_string)
    schedule = schedule.dropna(subset=["game_date_et"]).drop_duplicates("contest_id")
    games = games.merge(schedule, on="contest_id", how="inner", validate="many_to_one")

    # Exactly two D-I team rows per contest; home/away IDs come from the game record.
    row_counts = games.groupby("contest_id").size()
    valid_ids = set(row_counts[row_counts == 2].index)
    games = games[games["contest_id"].isin(valid_ids)].copy()

    from game_projection import project_game
    scored = []
    exclusions = Counter()
    snapshots_used = {}
    for contest_id, group in games.groupby("contest_id", sort=False):
        first = group.iloc[0]
        game_date = first["game_date_et"]
        snapshot = select_pregame_snapshot(snapshots, game_date)
        if snapshot is None:
            exclusions["no_pregame_ratings_snapshot"] += 1
            continue
        home_id, away_id = str(first["home_ncaa_team_id"]), str(first["away_ncaa_team_id"])
        home_row = group[group["team_ncaa_team_id"] == home_id]
        away_row = group[group["team_ncaa_team_id"] == away_id]
        if len(home_row) != 1 or len(away_row) != 1:
            exclusions["home_away_team_rows_unresolved"] += 1
            continue
        home_name, away_name = names[home_id], names[away_id]
        neutral_value = first.get("neutral_site", first.get("neutral", False))
        neutral = bool(neutral_value) if pd.notna(neutral_value) else False
        venue_value = first.get("venue")
        if venue_value is None or pd.isna(venue_value) or not str(venue_value).strip():
            venue_value = first.get("venue_name")
        venue_verified = (
            venue_value is not None and pd.notna(venue_value)
            and bool(str(venue_value).strip()) and not neutral
        )
        game = {
            "home_team": home_name, "away_team": away_name,
            "neutral": neutral,
            # Venue is not assumed verified unless the schedule explicitly provides one.
            "home_venue_verified": venue_verified,
        }
        try:
            projection = project_game(game, snapshot["ratings"])
        except (KeyError, TypeError, ValueError) as exc:
            exclusions["projection_failed"] += 1
            continue
        actual_home = float(home_row.iloc[0]["pts"])
        actual_away = float(away_row.iloc[0]["pts"])
        scored.append({
            "date": game_date, "contest_id": str(contest_id),
            "home_team": home_name, "away_team": away_name,
            "predicted_home": projection["projected_home_points"],
            "predicted_away": projection["projected_away_points"],
            "actual_home": actual_home, "actual_away": actual_away,
            "predicted_total": projection["projected_total"],
            "actual_total": actual_home + actual_away,
            "predicted_margin": projection["projected_spread_home"],
            "actual_margin": actual_home - actual_away,
            "ratings_data_as_of": snapshot["ratings"].get("data_as_of"),
            "ratings_generated_at_utc": snapshot["ratings"].get("generated_at_utc"),
            "ratings_commit": snapshot["sha"],
            "home_advantage_applied": projection["home_advantage_applied_per_100"],
        })
        snapshots_used[game_date] = snapshot["sha"]

    daily = {}
    for game_date in sorted({row["date"] for row in scored}):
        daily[game_date] = _metric_block([row for row in scored if row["date"] == game_date])
    return {
        "schema_version": 1,
        "season": season,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "method": "Walk-forward ratings snapshots: for each game date, use only the latest committed ratings snapshot generated before that ET date and with data_as_of earlier than the game date.",
        "games_scored": len(scored),
        "game_dates_scored": sorted(daily),
        "snapshot_versions_available": len(snapshots),
        "snapshot_versions_used": len(set(snapshots_used.values())),
        "overall_metrics": _metric_block(scored),
        "daily_metrics": daily,
        "exclusions": dict(exclusions),
        "predictions": scored,
        "validation_warning": (
            "Projection-only validation. No sportsbook prices, market baselines, probabilities, "
            "or wagers are evaluated. Home-court advantage is applied only where the historical "
            "schedule provides a verified venue; sample size and season coverage are limited."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, default=datetime.now(ET).year + (datetime.now(ET).month >= 7))
    parser.add_argument("--output", type=Path, default=Path("data/model-backtest-latest.json"))
    args = parser.parse_args()
    report = build_backtest(args.season)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "games_scored": report["games_scored"],
        "game_dates_scored": report["game_dates_scored"],
        "overall_metrics": report["overall_metrics"],
        "exclusions": report["exclusions"],
    }, indent=2))


if __name__ == "__main__":
    main()
