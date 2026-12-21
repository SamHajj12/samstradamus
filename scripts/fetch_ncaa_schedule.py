"""Fetch today's men's D-I schedule from the public SportsDataverse NCAA feed.

The NCAA MBB team crosswalk is used to keep only teams in the D-I universe.
The feed does not expose a verified venue or neutral-site flag in its documented
schedule schema, so this adapter deliberately leaves both unknown.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

BASE = "https://raw.githubusercontent.com/sportsdataverse/ncaa-mbb-hoops-data/main/mbb"
USER_AGENT = "Samstradamus-schedule/1.0 (public NCAA schedule research)"


def fetch_parquet(path: str) -> pd.DataFrame:
    response = requests.get(f"{BASE}/{path}", headers={"User-Agent": USER_AGENT}, timeout=90)
    response.raise_for_status()
    if not response.content:
        raise RuntimeError(f"Empty NCAA schedule response: {path}")
    import io
    return pd.read_parquet(io.BytesIO(response.content), engine="pyarrow")


def _score_present(value: object) -> bool:
    return value is not None and not pd.isna(value)


def _normalized_dates(values: pd.Series) -> pd.Series:
    """Normalize mixed ISO and month/day/year schedule dates to YYYY-MM-DD."""
    parsed = pd.to_datetime(values, errors="coerce", format="mixed")
    return parsed.dt.strftime("%Y-%m-%d").fillna("")


def _normalized_dates(values: pd.Series) -> pd.Series:
    """Normalize mixed ISO and month/day/year schedule dates to YYYY-MM-DD."""
    parsed = pd.to_datetime(values, errors="coerce", format="mixed")
    return parsed.dt.strftime("%Y-%m-%d").fillna("")


def _schema_columns(schedule: pd.DataFrame) -> tuple[str, str, str]:
    date_col = next((key for key in ("game_date", "date", "start_date") if key in schedule.columns), None)
    home_col = next((key for key in ("home", "home_team", "home_team_name") if key in schedule.columns), None)
    away_col = next((key for key in ("away", "away_team", "away_team_name") if key in schedule.columns), None)
    if not all((date_col, home_col, away_col)):
        raise ValueError(f"schedule schema missing date/home/away fields; actual columns: {list(schedule.columns)}")
    return date_col, home_col, away_col


def build_today_rows(schedule: pd.DataFrame, teams: pd.DataFrame, today: str) -> list[dict]:
    required_teams = {"id", "team"}
    if not required_teams.issubset(teams.columns):
        raise ValueError(f"team crosswalk missing columns: {sorted(required_teams - set(teams.columns))}")
    date_col = next((key for key in ("game_date", "date", "start_date") if key in schedule.columns), None)
    home_col = next((key for key in ("home", "home_team", "home_team_name") if key in schedule.columns), None)
    away_col = next((key for key in ("away", "away_team", "away_team_name") if key in schedule.columns), None)
    if not all((date_col, home_col, away_col)):
        raise ValueError(f"schedule schema missing date/home/away fields; actual columns: {list(schedule.columns)}")
    crosswalk = teams.drop_duplicates("id")
    d1_names = {str(x).strip().casefold(): str(x).strip() for x in crosswalk["team"]}
    d1_ids = {str(row.id).strip(): str(row.team).strip() for row in crosswalk.itertuples(index=False)}
    rows = []
    normalized_dates = _normalized_dates(schedule[date_col])
    for position, raw in enumerate(schedule.to_dict(orient="records")):
        date = normalized_dates.iloc[position]
        if date != today:
            continue
        home = str(raw.get(home_col, "")).strip()
        away = str(raw.get(away_col, "")).strip()
        home = d1_names.get(home.casefold(), d1_ids.get(home))
        away = d1_names.get(away.casefold(), d1_ids.get(away))
        if home is None or away is None:
            continue
        hs = raw.get("home_score", raw.get("home_points"))
        aws = raw.get("away_score", raw.get("away_points"))
        raw_status = str(raw.get("status", raw.get("game_status", ""))).strip().casefold()
        if any(token in raw_status for token in ("cancel", "postpon")):
            status = "canceled" if "cancel" in raw_status else "postponed"
        elif any(token in raw_status for token in ("progress", "live", "in play", "halftime")):
            status = "in_progress"
        elif raw_status in {"final", "complete", "completed"}:
            status = "final"
        elif _score_present(hs) and _score_present(aws):
            status = "final"
        else:
            status = "scheduled"
        rows.append({
            "date": today,
            "home_team": home,
            "away_team": away,
            "gender": "men",
            "division": "D-I",
            "status": status,
            "neutral": False,
            "neutral_verified": False,
            "home_venue_verified": False,
            "venue": None,
            "tip_time_et": None,
            "event_id": str(raw.get("contest_id") or ""),
            "schedule_source": "sportsdataverse_ncaa_mbb_schedule",
        })
    return rows


def collect_today(season: int, today: str) -> dict:
    teams = fetch_parquet(f"team_ids/parquet/ncaa_mbb_team_ids_{season}.parquet")
    schedule = fetch_parquet(f"schedule/parquet/ncaa_mbb_schedule_{season}.parquet")
    rows = build_today_rows(schedule, teams, today)
    date_col, _, _ = _schema_columns(schedule)
    schedule_dates = _normalized_dates(schedule[date_col])
    valid_dates = sorted(value for value in schedule_dates.unique().tolist() if value)
    source_rows = schedule[schedule_dates == today]
    date_min = valid_dates[0] if valid_dates else None
    date_max = valid_dates[-1] if valid_dates else None
    requested_date_in_range = bool(date_min and date_min <= today <= date_max)
    if len(source_rows):
        coverage_status = "source_rows_present"
    elif not valid_dates:
        coverage_status = "schedule_has_no_parseable_dates"
    elif not requested_date_in_range:
        coverage_status = "requested_date_outside_schedule_range"
    else:
        coverage_status = "no_source_rows_on_requested_date"
    crosswalk_names = {str(x).strip().casefold() for x in teams["team"]}
    unmatched = []
    for raw in source_rows.to_dict(orient="records"):
        for field in ("home", "home_team", "home_team_name", "away", "away_team", "away_team_name"):
            value = str(raw.get(field, "")).strip()
            if value and value.casefold() not in crosswalk_names and value not in set(teams["id"].astype(str)):
                unmatched.append(value)
    return {
        "source": "sportsdataverse_ncaa_mbb_schedule",
        "season": season,
        "date": today,
        "rows": rows,
        "source_rows_for_date": len(source_rows),
        "schedule_total_rows": int(len(schedule)),
        "schedule_date_min": date_min,
        "schedule_date_max": date_max,
        "requested_date_in_range": requested_date_in_range,
        "coverage_status": coverage_status,
        "unmatched_team_values": sorted(set(unmatched)),
        "unmatched_team_value_count": len(set(unmatched)),
        "schedule_columns": list(schedule.columns),
        "d1_games_found": len(rows),
        "limitations": [
            "This is a once-daily public data snapshot, not a live scoreboard.",
            "The documented NCAA schedule table has no tip time, venue, or neutral-site field.",
            "Live/final/canceled states are used only when explicitly present in the source; score-only rows without a status are treated as final.",
            "Games omitted by the upstream schedule snapshot cannot be recovered by this adapter.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, default=int(os.environ.get("SEASON", datetime.now().year + (datetime.now().month >= 7))))
    parser.add_argument("--date", default=datetime.now(ZoneInfo("America/New_York")).date().isoformat())
    parser.add_argument("--output", type=Path, default=Path("data/todays-schedule.json"))
    args = parser.parse_args()
    result = collect_today(args.season, args.date)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("source", "date", "schedule_total_rows", "schedule_date_min", "schedule_date_max", "requested_date_in_range", "coverage_status", "source_rows_for_date", "d1_games_found", "limitations")}, indent=2))


if __name__ == "__main__":
    main()
