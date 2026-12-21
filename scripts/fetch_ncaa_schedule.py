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


def build_today_rows(schedule: pd.DataFrame, teams: pd.DataFrame, today: str) -> list[dict]:
    required_teams = {"id", "team"}
    if not required_teams.issubset(teams.columns):
        raise ValueError(f"team crosswalk missing columns: {sorted(required_teams - set(teams.columns))}")
    date_col = next((key for key in ("game_date", "date", "start_date") if key in schedule.columns), None)
    home_col = next((key for key in ("home", "home_team", "home_team_name") if key in schedule.columns), None)
    away_col = next((key for key in ("away", "away_team", "away_team_name") if key in schedule.columns), None)
    if not all((date_col, home_col, away_col)):
        raise ValueError(f"schedule schema missing date/home/away fields; actual columns: {list(schedule.columns)}")
    if not required_teams.issubset(teams.columns):
        raise ValueError(f"team crosswalk missing columns: {sorted(required_teams - set(teams.columns))}")
    crosswalk = teams.drop_duplicates("id")
    d1_names = {str(x).strip().casefold(): str(x).strip() for x in crosswalk["team"]}
    rows = []
    for raw in schedule.to_dict(orient="records"):
        date = str(raw.get(date_col, ""))[:10]
        if date != today:
            continue
        home = str(raw.get(home_col, "")).strip()
        away = str(raw.get(away_col, "")).strip()
        if home.casefold() not in d1_names or away.casefold() not in d1_names:
            continue
        home = d1_names[home.casefold()]
        away = d1_names[away.casefold()]
        hs = raw.get("home_score", raw.get("home_points"))
        aws = raw.get("away_score", raw.get("away_points"))
        final = _score_present(hs) and _score_present(aws)
        rows.append({
            "date": today,
            "home_team": home,
            "away_team": away,
            "gender": "men",
            "division": "D-I",
            "status": "final" if final else "scheduled",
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
    return {
        "source": "sportsdataverse_ncaa_mbb_schedule",
        "season": season,
        "date": today,
        "rows": rows,
        "source_rows_for_date": int((schedule[date_col].astype(str).str[:10] == today).sum()),
        "schedule_columns": list(schedule.columns),
        "d1_games_found": len(rows),
        "limitations": [
            "This is a once-daily public data snapshot, not a live scoreboard.",
            "The documented NCAA schedule table has no tip time, venue, or neutral-site field.",
            "Scores present in this snapshot are treated as final; in-progress status is not available.",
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
    print(json.dumps({k: result[k] for k in ("source", "date", "source_rows_for_date", "d1_games_found", "limitations")}, indent=2))


if __name__ == "__main__":
    main()
