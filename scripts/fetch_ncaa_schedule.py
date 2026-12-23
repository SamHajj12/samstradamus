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
    if any(token in value for token in ("scheduled", "pre_game", "pregame", "preview")):
        return "scheduled"
    if value in {"final", "complete", "completed", "status_final"}:
        return "final"
    if _score_present(home_score) and _score_present(away_score):
        return "final"
    return "scheduled"


def _make_row(today: str, home: str, away: str, status: str, event_id: str,
              source: str, neutral: object = None, venue: object = None,
              tip_time: object = None, home_score: object = None,
              away_score: object = None) -> dict:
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
        "actual_home_points": float(home_score) if _score_present(home_score) else None,
        "actual_away_points": float(away_score) if _score_present(away_score) else None,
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
                              "sportsdataverse_ncaa_mbb_schedule",
                              home_score=hs, away_score=aws))
    return rows


def parse_espn_scoreboard(payload: dict, teams: pd.DataFrame, today: str,
                          espn_to_ncaa: dict[str, str] | None = None) -> list[dict]:
    """Parse ESPN events using ESPN IDs bridged to NCAA school IDs.

    The NCAA team_ids asset contains stats.ncaa.org IDs, not ESPN IDs. When the
    SportsDataverse alias bridge is supplied, only ESPN IDs mapped through an
    NCAA school ID in the current D-I team crosswalk are retained.
    """
    d1_names, d1_ids = _team_lookup(teams)
    espn_to_ncaa = espn_to_ncaa or {}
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
            # ESPN IDs are not stats.ncaa.org IDs. Resolve through the published
            # SportsDataverse alias bridge first; exact names remain a fallback
            # for deterministic unit fixtures and crosswalk outages.
            ncaa_id = espn_to_ncaa.get(team_id)
            return d1_ids.get(ncaa_id) if ncaa_id else d1_names.get(name.casefold())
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
        row = _make_row(
            today, home, away, status, f"espn:{event.get('id', '')}",
            "espn_public_scoreboard", neutral if isinstance(neutral, bool) else None,
            venue, event.get("date"),
            home_score=home_item.get("score"), away_score=away_item.get("score")
        )
        row["home_display_name"] = str((home_item.get("team") or {}).get("displayName") or "")
        row["away_display_name"] = str((away_item.get("team") or {}).get("displayName") or "")
        rows.append(row)
    return rows


def fetch_release_parquet(url: str) -> pd.DataFrame:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    response.raise_for_status()
    if not response.content:
        raise RuntimeError(f"Empty crosswalk response: {url}")
    import io
    return pd.read_parquet(io.BytesIO(response.content), engine="pyarrow")


def build_espn_ncaa_bridge(
    teams: pd.DataFrame, crosswalk: pd.DataFrame, season: int | None = None
) -> dict[str, str]:
    """Map season-specific stats.ncaa.org team IDs to persistent ESPN team IDs."""
    required = {"season", "ncaa_team_id", "espn_team_id"}
    if not required.issubset(crosswalk.columns):
        raise ValueError(f"NCAA/ESPN crosswalk missing columns: {sorted(required - set(crosswalk.columns))}")
    ncaa_ids = set(teams["id"].astype(str).str.strip())
    rows = crosswalk.copy()
    if season is not None:
        season_label = f"{season - 1}-{str(season)[-2:]}"
        rows = rows[rows["season"].astype(str).str.strip() == season_label]
    rows["ncaa_team_id"] = rows["ncaa_team_id"].astype(str).str.strip()
    rows["espn_team_id"] = rows["espn_team_id"].astype(str).str.strip()
    rows = rows[
        rows["ncaa_team_id"].isin(ncaa_ids)
        & rows["espn_team_id"].ne("")
        & rows["espn_team_id"].str.casefold().ne("nan")
    ]
    # A season-specific NCAA team ID must resolve to exactly one ESPN ID.
    counts = rows.groupby("ncaa_team_id")["espn_team_id"].nunique()
    ambiguous = set(counts[counts > 1].index)
    rows = rows[~rows["ncaa_team_id"].isin(ambiguous)].drop_duplicates("ncaa_team_id")
    return dict(zip(rows["espn_team_id"], rows["ncaa_team_id"]))


def fetch_espn_today(teams: pd.DataFrame, today: str,
                     aliases: pd.DataFrame | None = None) -> tuple[list[dict], dict]:
    response = requests.get(
        ESPN_SCOREBOARD,
        params={"dates": today.replace("-", ""), "groups": 50, "limit": 500},
        headers={"User-Agent": USER_AGENT}, timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    season = int(today[:4]) + (int(today[5:7]) >= 7)
    bridge = build_espn_ncaa_bridge(teams, aliases, season) if aliases is not None else {}
    rows = parse_espn_scoreboard(payload, teams, today, bridge)
    return rows, {
        "espn_events_returned": len(payload.get("events", [])),
        "espn_d1_games_matched": len(rows),
        "espn_id_bridge_rows": len(bridge),
        "espn_crosswalk_rows_loaded": len(aliases) if aliases is not None else 0,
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
    # Alias asset bridges ESPN team IDs to stats.ncaa.org school IDs. Filtered
    # against the season's NCAA team list, it preserves the D-I population.
    crosswalk_url = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/mbb_crosswalk/ncaa_espn_team_crosswalk.parquet"
    crosswalk_error = None
    try:
        crosswalk = fetch_release_parquet(crosswalk_url)
        if crosswalk.empty:
            raise ValueError("NCAA/ESPN crosswalk download returned an empty table")
    except Exception as exc:
        crosswalk = None
        crosswalk_error = f"{type(exc).__name__}: {exc}"
    date_col, _, _ = _schema_columns(schedule)
    schedule_dates = _normalized_dates(schedule[date_col])
    valid_dates = sorted(value for value in schedule_dates.unique().tolist() if value)
    source_rows = schedule[schedule_dates == today]
    date_min, date_max = (valid_dates[0], valid_dates[-1]) if valid_dates else (None, None)
    try:
        espn_rows, espn_diagnostics = fetch_espn_today(teams, today, crosswalk)
        espn_error = None
    except Exception as exc:
        espn_rows, espn_diagnostics = [], {"espn_events_returned": None, "espn_d1_games_matched": 0, "espn_id_bridge_rows": 0, "espn_crosswalk_rows_loaded": 0}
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
    elif not valid_dates:
        coverage_status = "schedule_has_no_parseable_dates"
    elif not (date_min <= today <= date_max):
        # The archive's known date range is definitive for this source; a
        # simultaneous ESPN outage should not mask that diagnostic.
        coverage_status = "requested_date_outside_schedule_range"
    elif espn_error:
        coverage_status = "scoreboard_unavailable_and_archive_empty"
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
        "espn_crosswalk_error": crosswalk_error,
        "limitations": [
            "ESPN's public scoreboard is an unofficial, undocumented endpoint and may change.",
            "ESPN team IDs are bridged to season-specific stats.ncaa.org team IDs through the SportsDataverse NCAA/ESPN team crosswalk; unmatched events are excluded.",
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
    keys = ("source", "date", "coverage_status", "espn_events_returned", "espn_crosswalk_rows_loaded", "espn_id_bridge_rows", "espn_d1_games_matched",
            "archive_d1_games_found", "d1_games_found", "espn_error", "limitations")
    print(json.dumps({k: result.get(k) for k in keys}, indent=2))


if __name__ == "__main__":
    main()
