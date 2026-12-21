"""Fetch the men's D-I slate from ESPN's public scoreboard, with SportsDataverse fallback.

SportsDataverse remains the historical archive/crosswalk. ESPN is queried for the
requested date because the archive snapshot can lag the current day. Only teams
matched to the SportsDataverse D-I crosswalk are emitted.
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
ESPN_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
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


def _team_lookup(teams: pd.DataFrame) -> tuple[dict[str, str], dict[str, str]]:
    required = {"id", "team"}
    if not required.issubset(teams.columns):
        raise ValueError(f"team crosswalk missing columns: {sorted(required - set(teams.columns))}")
    clean = teams.drop_duplicates("id")
    names = {str(x).strip().casefold(): str(x).strip() for x in clean["team"]}
    ids = {str(row.id).strip(): str(row.team).strip() for row in clean.itertuples(index=False)}
    return names, ids


def _status(raw_status: str, home_score: object, away_score: object) -> str:
    value = raw_status.strip().casefold()
    if any(token in value for token in ("cancel", "postpon")):
        return "canceled" if "cancel" in value else "postponed"
    if any(token in value for token in ("progress", "live", "in play", "halftime", "half time")):
        return "in_progress"
    if value in {"final", "complete", "completed", "status_final"}:
        return "final"
    if _score_present(home_score) and _score_present(away_score):
        return "final"
    return "scheduled"


def _make_row(today: str, home: str, away: str, status: str, event_id: str,
              source: str, neutral: object = None, venue: object = None,
              tip_time: object = None) -> dict:
    neutral_verified = isinstance(neutral, bool)
    venue_verified = bool(venue)
    return {
        "date": today, "home_team": home, "away_team": away,
        "gender": "men", "division": "D-I", "status": status,
        "neutral": bool(neutral) if neutral_verified else False,
        "neutral_verified": neutral_verified,
        "home_venue_verified": venue_verified and neutral_verified,
        "venue": str(venue) if venue else None,
        "tip_time_et": tip_time,
        "event_id": event_id, "schedule_source": source,
    }


def build_today_rows(schedule: pd.DataFrame, teams: pd.DataFrame, today: str) -> list[dict]:
    date_col = next((key for key in ("game_date", "date", "start_date") if key in schedule.columns), None)
    home_col = next((key for key in ("home", "home_team", "home_team_name") if key in schedule.columns), None)
    away_col = next((key for key in ("away", "away_team", "away_team_name") if key in schedule.columns), None)
    if not all((date_col, home_col, away_col)):
        raise ValueError(f"schedule schema missing date/home/away fields; actual columns: {list(schedule.columns)}")
    d1_names, d1_ids = _team_lookup(teams)
    rows = []
    normalized_dates = _normalized_dates(schedule[date_col])
    for position, raw in enumerate(schedule.to_dict(orient="records")):
        if normalized_dates.iloc[position] != today:
            continue
        raw_home, raw_away = str(raw.get(home_col, "")).strip(), str(raw.get(away_col, "")).strip()
        home = d1_names.get(raw_home.casefold(), d1_ids.get(raw_home))
        away = d1_names.get(raw_away.casefold(), d1_ids.get(raw_away))
        if home is None or away is None:
            continue
        hs = raw.get("home_score", raw.get("home_points"))
        aws = raw.get("away_score", raw.get("away_points"))
        status = _status(str(raw.get("status", raw.get("game_status", ""))), hs, aws)
        rows.append(_make_row(today, home, away, status, str(raw.get("contest_id") or ""),
                              "sportsdataverse_ncaa_mbb_schedule"))
    return rows


def parse_espn_scoreboard(payload: dict, teams: pd.DataFrame, today: str) -> list[dict]:
    """Parse ESPN scoreboard events and retain only crosswalk-matched D-I teams."""
    d1_names, d1_ids = _team_lookup(teams)
    rows = []
    for event in payload.get("events", []):
        competitions = event.get("competitions") or []
        if not competitions:
            continue
        competition = competitions[0]
        competitors = competition.get("competitors") or []
        home_item = next((x for x in competitors if x.get("homeAway") == "home"), None)
        away_item = next((x for x in competitors if x.get("homeAway") == "away"), None)
        if not home_item or not away_item:
            continue
        def resolve(item: dict) -> str | None:
            team = item.get("team") or {}
            name = str(team.get("displayName") or team.get("name") or "").strip()
            team_id = str(team.get("id") or "").strip()
            return d1_names.get(name.casefold(), d1_ids.get(team_id))
        home, away = resolve(home_item), resolve(away_item)
        if not home or not away:
            continue
        event_date = event.get("date") or ""
        try:
            parsed = pd.Timestamp(event_date)
            if parsed.tzinfo is not None:
                local_date = parsed.tz_convert("America/New_York").date().isoformat()
            else:
                local_date = parsed.date().isoformat()
        except Exception:
            local_date = today
        if local_date != today:
            continue
        status_obj = (competition.get("status") or event.get("status") or {}).get("type") or {}
        status = _status(str(status_obj.get("name") or status_obj.get("description") or ""),
                         home_item.get("score"), away_item.get("score"))
        venue_obj = competition.get("venue") or {}
        venue = venue_obj.get("fullName")
        neutral = competition.get("neutralSite")
        rows.append(_make_row(
            today, home, away, status, f"espn:{event.get('id', '')}",
            "espn_public_scoreboard", neutral if isinstance(neutral, bool) else None,
            venue, event.get("date")
        ))
    return rows


def fetch_espn_today(teams: pd.DataFrame, today: str) -> tuple[list[dict], dict]:
    response = requests.get(
        ESPN_SCOREBOARD,
        params={"dates": today.replace("-", ""), "groups": 50, "limit": 500},
        headers={"User-Agent": USER_AGENT}, timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    rows = parse_espn_scoreboard(payload, teams, today)
    return rows, {
        "espn_events_returned": len(payload.get("events", [])),
        "espn_d1_games_matched": len(rows),
        "espn_source": ESPN_SCOREBOARD,
    }


def _schema_columns(schedule: pd.DataFrame) -> tuple[str, str, str]:
    date_col = next((key for key in ("game_date", "date", "start_date") if key in schedule.columns), None)
    home_col = next((key for key in ("home", "home_team", "home_team_name") if key in schedule.columns), None)
    away_col = next((key for key in ("away", "away_team", "away_team_name") if key in schedule.columns), None)
    if not all((date_col, home_col, away_col)):
        raise ValueError(f"schedule schema missing date/home/away fields; actual columns: {list(schedule.columns)}")
    return date_col, home_col, away_col


def collect_today(season: int, today: str) -> dict:
    teams = fetch_parquet(f"team_ids/parquet/ncaa_mbb_team_ids_{season}.parquet")
    schedule = fetch_parquet(f"schedule/parquet/ncaa_mbb_schedule_{season}.parquet")
    date_col, _, _ = _schema_columns(schedule)
    schedule_dates = _normalized_dates(schedule[date_col])
    valid_dates = sorted(value for value in schedule_dates.unique().tolist() if value)
    source_rows = schedule[schedule_dates == today]
    date_min, date_max = (valid_dates[0], valid_dates[-1]) if valid_dates else (None, None)
    try:
        espn_rows, espn_diagnostics = fetch_espn_today(teams, today)
        espn_error = None
    except Exception as exc:
        espn_rows, espn_diagnostics = [], {"espn_events_returned": None, "espn_d1_games_matched": 0}
        espn_error = f"{type(exc).__name__}: {exc}"
    archive_rows = build_today_rows(schedule, teams, today)
    # ESPN is preferred for current-day status/venue; archive fills gaps. Deduplicate by matchup.
    rows_by_matchup = {(r["home_team"].casefold(), r["away_team"].casefold()): r for r in archive_rows}
    rows_by_matchup.update({(r["home_team"].casefold(), r["away_team"].casefold()): r for r in espn_rows})
    rows = list(rows_by_matchup.values())
    if espn_rows:
        coverage_status = "current_scoreboard_rows_present"
    elif archive_rows:
        coverage_status = "archive_rows_only"
    elif espn_error:
        coverage_status = "scoreboard_unavailable_and_archive_empty"
    elif not valid_dates:
        coverage_status = "schedule_has_no_parseable_dates"
    elif not (date_min <= today <= date_max):
        coverage_status = "requested_date_outside_schedule_range"
    else:
        coverage_status = "no_source_rows_on_requested_date"
    unmatched = []
    crosswalk_names = {str(x).strip().casefold() for x in teams["team"]}
    for raw in source_rows.to_dict(orient="records"):
        for field in ("home", "home_team", "home_team_name", "away", "away_team", "away_team_name"):
            value = str(raw.get(field, "")).strip()
            if value and value.casefold() not in crosswalk_names and value not in set(teams["id"].astype(str)):
                unmatched.append(value)
    return {
        "source": "espn_public_scoreboard+ sportsdataverse_ncaa_mbb_schedule",
        "season": season, "date": today, "rows": rows,
        "source_rows_for_date": int(len(source_rows)),
        "schedule_total_rows": int(len(schedule)),
        "schedule_date_min": date_min, "schedule_date_max": date_max,
        "requested_date_in_range": bool(date_min and date_min <= today <= date_max),
        "coverage_status": coverage_status,
        "archive_d1_games_found": len(archive_rows), "d1_games_found": len(rows),
        "unmatched_team_values": sorted(set(unmatched)),
        "unmatched_team_value_count": len(set(unmatched)),
        "schedule_columns": list(schedule.columns),
        **espn_diagnostics,
        "espn_error": espn_error,
        "limitations": [
            "ESPN's public scoreboard is an unofficial, undocumented endpoint and may change.",
            "Only ESPN events whose team names/IDs match the SportsDataverse D-I crosswalk are included.",
            "SportsDataverse remains a historical archive and may lag the current date.",
            "Tip time is the ESPN event timestamp; verify timezone/display before user-facing publication.",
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
    keys = ("source", "date", "coverage_status", "espn_events_returned", "espn_d1_games_matched",
            "archive_d1_games_found", "d1_games_found", "espn_error", "limitations")
    print(json.dumps({k: result.get(k) for k in keys}, indent=2))


if __name__ == "__main__":
    main()
