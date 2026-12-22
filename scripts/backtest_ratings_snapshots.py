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
ESPN_SCHEDULE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_mens_college_basketball_schedules/mbb_schedule_{season}.parquet"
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


def _game_start_utc(value):
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.tz_localize(ET)
    return parsed.tz_convert("UTC").to_pydatetime()


def select_pregame_snapshot(snapshots, game_date, game_start=None):
    """Select the latest ratings file proven to predate tip; fall back to prior ET date."""
    target = date.fromisoformat(str(game_date)[:10])
    tip_utc = _game_start_utc(game_start) if game_start is not None else None
    eligible = []
    for item in snapshots:
        ratings = item["ratings"]
        data_as_of = ratings.get("data_as_of")
        if not data_as_of:
            continue
        data_date = date.fromisoformat(str(data_as_of)[:10])
        generated = item["generated_at"]
        if tip_utc is not None:
            # A same-day data cutoff is safe only if the snapshot itself predates tip.
            if data_date > target or generated >= tip_utc:
                continue
        else:
            # Without a trustworthy tip time, require a strictly prior-day snapshot.
            if data_date >= target or generated.astimezone(ET).date() >= target:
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


def fetch_espn_schedule(season):
    url = ESPN_SCHEDULE.format(season=season)
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=90)
    response.raise_for_status()
    if not response.content:
        raise RuntimeError("Empty ESPN schedule response")
    return pd.read_parquet(io.BytesIO(response.content), engine="pyarrow")


def _metric_block(rows, total_prediction_key="predicted_total",
                  margin_prediction_key="predicted_margin"):
    if not rows:
        return None
    total_errors = [r[total_prediction_key] - r["actual_total"] for r in rows]
    margin_errors = [r[margin_prediction_key] - r["actual_margin"] for r in rows]
    return {
        "games": len(rows),
        "total_mae_points": round(float(np.mean(np.abs(total_errors))), 3),
        "total_bias_points": round(float(np.mean(total_errors)), 3),
        "spread_margin_mae_points": round(float(np.mean(np.abs(margin_errors))), 3),
        "home_margin_bias_points": round(float(np.mean(margin_errors)), 3),
    }


def apply_walk_forward_bias_adjustment(rows, min_history_games=60, min_history_dates=3):
    """Correct only using completed, earlier-date projection errors; never same-day outcomes."""
    adjusted = [dict(row) for row in rows]
    for row in adjusted:
        prior = [candidate for candidate in adjusted if candidate["date"] < row["date"]]
        prior_dates = sorted({candidate["date"] for candidate in prior})
        if len(prior) < min_history_games or len(prior_dates) < min_history_dates:
            row["bias_adjusted_total"] = None
            row["bias_adjusted_margin"] = None
            row["bias_training_games"] = 0
            row["bias_training_through"] = None
            continue
        total_bias = float(np.mean([
            candidate["predicted_total"] - candidate["actual_total"] for candidate in prior
        ]))
        margin_bias = float(np.mean([
            candidate["predicted_margin"] - candidate["actual_margin"] for candidate in prior
        ]))
        row["bias_adjusted_total"] = round(row["predicted_total"] - total_bias, 3)
        row["bias_adjusted_margin"] = round(row["predicted_margin"] - margin_bias, 3)
        row["bias_training_games"] = len(prior)
        row["bias_training_through"] = prior_dates[-1]
        row["bias_training_total_error"] = round(total_bias, 3)
        row["bias_training_margin_error"] = round(margin_bias, 3)
    return adjusted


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

    # The NCAA schedule archive has dates but no reliable historical tip times or venue flags.
    # Join ESPN's public schedule only to obtain historical game start, neutral-site and venue metadata.
    espn_schedule_error = None
    espn_schedule_games_matched = 0
    if "espn_game_id" in games.columns:
        try:
            espn_schedule = fetch_espn_schedule(season)
            required_espn = {"id", "game_date_time", "time_valid", "neutral_site", "venue_full_name"}
            missing_espn = required_espn - set(espn_schedule.columns)
            if missing_espn:
                raise RuntimeError(f"ESPN schedule schema missing columns: {sorted(missing_espn)}")
            espn_schedule["id"] = espn_schedule["id"].astype(str).str.strip()
            espn_schedule = espn_schedule.drop_duplicates("id")
            espn_schedule["game_date_time"] = pd.to_datetime(espn_schedule["game_date_time"], errors="coerce")
            espn_schedule.loc[~espn_schedule["time_valid"].fillna(False).astype(bool), "game_date_time"] = pd.NaT
            games["espn_game_id"] = games["espn_game_id"].astype(str).str.strip()
            games = games.merge(
                espn_schedule[["id", "game_date_time", "neutral_site", "venue_full_name"]],
                left_on="espn_game_id", right_on="id", how="left", validate="many_to_one"
            ).drop(columns=["id"])
            espn_schedule_games_matched = int(
                games.groupby("contest_id")["game_date_time"].first().notna().sum()
            )
        except Exception as exc:
            espn_schedule_error = f"{type(exc).__name__}: {exc}"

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
        game_start = first.get("game_date_time")
        snapshot = select_pregame_snapshot(snapshots, game_date, game_start=game_start)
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
        neutral_value = first.get("neutral_site")
        neutral_known = neutral_value is not None and pd.notna(neutral_value)
        neutral = bool(neutral_value) if neutral_known else False
        venue_value = first.get("venue_full_name")
        venue_verified = (
            venue_value is not None and pd.notna(venue_value)
            and bool(str(venue_value).strip()) and neutral_known and not neutral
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
    bias_adjusted = apply_walk_forward_bias_adjustment(scored)
    adjusted_rows = [row for row in bias_adjusted if row["bias_adjusted_total"] is not None]
    adjusted_daily = {}
    for game_date in sorted({row["date"] for row in adjusted_rows}):
        adjusted_daily[game_date] = _metric_block(
            [row for row in adjusted_rows if row["date"] == game_date],
            total_prediction_key="bias_adjusted_total",
            margin_prediction_key="bias_adjusted_margin",
        )
    return {
        "schema_version": 1,
        "season": season,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "method": "Walk-forward ratings snapshots: use the latest committed ratings file generated before verified ESPN tip time, with data_as_of no later than the game date; if tip time is unavailable, require a strictly prior-ET-date snapshot.",
        "games_scored": len(scored),
        "game_dates_scored": sorted(daily),
        "snapshot_versions_available": len(snapshots),
        "snapshot_versions_used": len(set(snapshots_used.values())),
        "espn_schedule_games_matched": espn_schedule_games_matched,
        "espn_schedule_fetch_error": espn_schedule_error,
        "overall_metrics": _metric_block(scored),
        "daily_metrics": daily,
        "walk_forward_bias_adjusted_metrics": _metric_block(
            adjusted_rows, total_prediction_key="bias_adjusted_total",
            margin_prediction_key="bias_adjusted_margin",
        ),
        "bias_adjusted_daily_metrics": adjusted_daily,
        "bias_adjustment_coverage": {
            "games": len(adjusted_rows), "dates": len(adjusted_daily),
            "minimum_prior_games": 60, "minimum_prior_dates": 3,
        },
        "exclusions": dict(exclusions),
        "predictions": bias_adjusted,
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
        "walk_forward_bias_adjusted_metrics": report["walk_forward_bias_adjusted_metrics"],
        "bias_adjustment_coverage": report["bias_adjustment_coverage"],
        "exclusions": report["exclusions"],
    }, indent=2))


if __name__ == "__main__":
    main()
