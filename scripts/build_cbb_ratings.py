#!/usr/bin/env python3
"""Build a reproducible, all-team NCAA MBB rating snapshot from daily NCAA data.

Inputs are the current-season Parquet datasets published by sportsdataverse/
ncaa-mbb-hoops-data. Ratings are estimated from completed D-I vs D-I games only.
This script never writes betting picks or odds.
"""
from __future__ import annotations

import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

BASE = "https://raw.githubusercontent.com/sportsdataverse/ncaa-mbb-hoops-data/main/mbb"
OUT = Path("data/cbb-team-ratings.json")
USER_AGENT = "Samstradamus-data-pipeline/1.0 (public NCAA stats research)"


def season_year(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    return now.year + (1 if now.month >= 7 else 0)


def fetch_bytes(url: str) -> bytes:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=90)
    response.raise_for_status()
    if not response.content:
        raise RuntimeError(f"Empty upstream response: {url}")
    return response.content


def read_parquet(path: str) -> pd.DataFrame:
    url = f"{BASE}/{path}"
    return pd.read_parquet(io.BytesIO(fetch_bytes(url)), engine="pyarrow")


def check_manifest(dataset: str, year: int, max_age_hours: int = 36) -> dict:
    url = f"{BASE}/{dataset}/manifest.csv"
    frame = pd.read_csv(io.BytesIO(fetch_bytes(url)))
    row = frame[(frame["dataset"] == dataset) & (frame["season"].astype(int) == year)]
    if len(row) != 1:
        raise RuntimeError(f"Manifest must contain exactly one {dataset}/{year} row")
    generated = pd.to_datetime(row.iloc[0]["generated_at_utc"], utc=True)
    age_hours = (datetime.now(timezone.utc) - generated.to_pydatetime()).total_seconds() / 3600
    if age_hours < -1 or age_hours > max_age_hours:
        raise RuntimeError(f"{dataset} snapshot is stale or future-dated: {generated}, age={age_hours:.1f}h")
    return {"generated_at_utc": generated.isoformat(), "row_count": int(row.iloc[0]["row_count"]), "age_hours": round(age_hours, 2)}


def numeric(frame: pd.DataFrame, columns: list[str]) -> None:
    for column in columns:
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")


def weighted_mean(values: pd.Series, weights: pd.Series) -> float | None:
    mask = values.notna() & weights.notna() & (weights > 0)
    if not mask.any():
        return None
    return float(np.average(values[mask], weights=weights[mask]))


def build() -> dict:
    year = int(os.environ.get("SEASON", season_year()))
    manifests = {name: check_manifest(name, year) for name in ("team_ids", "schedule", "team_box")}
    teams = read_parquet(f"team_ids/parquet/ncaa_mbb_team_ids_{year}.parquet")
    schedule = read_parquet(f"schedule/parquet/ncaa_mbb_schedule_{year}.parquet")
    games = read_parquet(f"team_box/parquet/ncaa_mbb_team_box_{year}.parquet")

    required_ids = {"id", "team", "season"}
    if not required_ids.issubset(teams.columns):
        raise RuntimeError(f"team_ids schema missing {sorted(required_ids - set(teams.columns))}")
    required_games = {
        "contest_id", "team_ncaa_team_id", "home_ncaa_team_id", "away_ncaa_team_id",
        "o_poss", "ortg", "drtg", "e_poss", "efg_pct", "orb_pct", "to", "fga", "fta",
        "tpa", "tpm", "fgm", "orb", "d_orb", "d_drb", "d_efg_pct", "d_to",
        "d_fga", "d_fta", "d_poss",
    }
    if not required_games.issubset(games.columns):
        raise RuntimeError(f"team_box schema missing {sorted(required_games - set(games.columns))}")
    if not {"contest_id", "game_date"}.issubset(schedule.columns):
        raise RuntimeError("schedule schema must include contest_id and game_date")

    teams = teams[teams["season"].astype(str).str.contains(str(year), regex=False)].copy()
    teams["id"] = teams["id"].astype(str)
    teams = teams.drop_duplicates("id")
    team_names = dict(zip(teams["id"], teams["team"]))
    d1_ids = set(team_names)

    for column in ("team_ncaa_team_id", "home_ncaa_team_id", "away_ncaa_team_id", "contest_id"):
        games[column] = games[column].astype(str)
    games = games[
        games["home_ncaa_team_id"].isin(d1_ids)
        & games["away_ncaa_team_id"].isin(d1_ids)
        & games["team_ncaa_team_id"].isin(d1_ids)
    ].copy()
    numeric(games, list(required_games - {
        "contest_id", "team_ncaa_team_id", "home_ncaa_team_id", "away_ncaa_team_id"
    }))
    games = games.merge(schedule[["contest_id", "game_date"]].drop_duplicates("contest_id"),
                        on="contest_id", how="inner", validate="many_to_one")
    games["game_date"] = pd.to_datetime(games["game_date"], errors="coerce")
    games = games.dropna(subset=["game_date", "ortg", "o_poss", "e_poss"])
    games = games[(games["o_poss"] > 0) & (games["e_poss"] > 0)]
    games["opponent_id"] = np.where(
        games["team_ncaa_team_id"] == games["home_ncaa_team_id"],
        games["away_ncaa_team_id"], games["home_ncaa_team_id"]
    )
    games["is_home"] = (games["team_ncaa_team_id"] == games["home_ncaa_team_id"]).astype(float)

    counts = games.groupby("contest_id").size()
    valid_games = set(counts[counts == 2].index)
    games = games[games["contest_id"].isin(valid_games)].copy()
    if games.empty or games["team_ncaa_team_id"].nunique() < 300:
        raise RuntimeError(f"Insufficient D-I coverage: {len(games)} team rows, {games['team_ncaa_team_id'].nunique()} teams")

    team_order = sorted(set(games["team_ncaa_team_id"]))
    index = {team_id: i for i, team_id in enumerate(team_order)}
    national_avg = float(np.average(games["ortg"], weights=games["o_poss"]))
    n = len(games)
    x = np.zeros((n, 2 * len(team_order) + 1), dtype=float)
    y = games["ortg"].to_numpy(dtype=float) - national_avg
    for row_num, row in enumerate(games.itertuples(index=False)):
        x[row_num, index[row.team_ncaa_team_id]] = 1.0
        x[row_num, len(team_order) + index[row.opponent_id]] = -1.0
        x[row_num, -1] = row.is_home
    penalty = np.eye(x.shape[1]) * 3.0
    penalty[-1, -1] = 0.0
    beta = np.linalg.solve(x.T @ x + penalty, x.T @ y)
    offense = beta[:len(team_order)]
    defense_effect = beta[len(team_order):2 * len(team_order)]
    offense -= offense.mean()
    defense_effect -= defense_effect.mean()
    home_advantage = float(beta[-1])

    records = []
    opponent_map = games.groupby("team_ncaa_team_id")["opponent_id"].apply(list).to_dict()
    for team_id in team_order:
        subset = games[games["team_ncaa_team_id"] == team_id].sort_values("game_date")
        i = index[team_id]
        adj_off = national_avg + float(offense[i])
        adj_def = national_avg - float(defense_effect[i])
        opponents = opponent_map.get(team_id, [])
        opp_net = [national_avg + offense[index[o]] - (national_avg - defense_effect[index[o]])
                   for o in opponents if o in index]
        last5 = subset.tail(5)
        records.append({
            "team_id": team_id,
            "team": team_names.get(team_id, team_id),
            "conference": teams.loc[teams["id"] == team_id, "conference"].iloc[0]
                if "conference" in teams.columns and (teams["id"] == team_id).any() else None,
            "games": int(len(subset)),
            "adj_off": round(adj_off, 2),
            "adj_def": round(adj_def, 2),
            "adj_em": round(adj_off - adj_def, 2),
            "adj_tempo": round(float(np.average(subset["e_poss"], weights=subset["o_poss"])), 2),
            "sos": round(float(np.mean(opp_net)), 2) if opp_net else None,
            "efg_pct": round(weighted_mean(subset["efg_pct"], subset["o_poss"]) or 0, 4),
            "tov_pct": round(float(subset["to"].sum() / max(1.0, (subset["fga"] + 0.44 * subset["fta"] + subset["to"]).sum())), 4),
            "orb_pct": round(weighted_mean(subset["orb_pct"], subset["o_poss"]) or 0, 4),
            "ftr": round(float(subset["fta"].sum() / max(1.0, subset["fga"].sum())), 4),
            "opp_efg_pct": round(weighted_mean(subset["d_efg_pct"], subset["d_poss"]) or 0, 4),
            "opp_tov_forced_pct": round(float(subset["d_to"].sum() / max(1.0, (subset["d_fga"] + 0.44 * subset["d_fta"] + subset["d_to"]).sum())), 4),
            "recent5_off": round(float(np.average(last5["ortg"], weights=last5["o_poss"])), 2),
            "recent5_def": round(float(np.average(last5["drtg"], weights=last5["d_poss"])), 2),
            "last_game_date": last5["game_date"].max().date().isoformat(),
        })

    return {
        "schema_version": 1,
        "source": "stats.ncaa.org via sportsdataverse/ncaa-mbb-hoops-data",
        "season": year,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "data_as_of": games["game_date"].max().date().isoformat(),
        "source_manifests": manifests,
        "coverage": {
            "d1_teams_in_crosswalk": int(len(d1_ids)),
            "teams_with_completed_d1_games": int(len(records)),
            "d1_vs_d1_games": int(len(valid_games)),
            "team_game_rows": int(len(games)),
        },
        "method": {
            "rating": "Ridge-adjusted offense/defense fit to team-game offensive rating; opponent defense included; home indicator estimated from the season sample.",
            "ridge_penalty": 3.0,
            "national_average": round(national_avg, 3),
            "estimated_home_advantage_points_per_100": round(home_advantage, 3),
            "tempo": "Possession-weighted mean of NCAA estimated possessions per game.",
            "four_factors": "Season-to-date box-score aggregates; eFG%, TOV%, ORB%, FTA/FGA. Defensive eFG% and forced-turnover rate included.",
            "recent_form": "Last five completed D-I games; raw ORtg/DRtg, not opponent-adjusted.",
            "limitations": "No player availability, travel/rest, DraftKings prices, or preseason priors are included. Early-season estimates are noisy; this is a transparent baseline, not a validated betting model.",
        },
        "teams": records,
    }


if __name__ == "__main__":
    result = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "coverage": result["coverage"], "data_as_of": result["data_as_of"]}))
