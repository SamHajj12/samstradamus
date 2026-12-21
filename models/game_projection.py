"""Deterministic baseline projections for men's D-I games.

Uses the published ratings snapshot only. This is a transparent baseline,
not a calibrated or validated wagering model.
"""
from __future__ import annotations

from typing import Any


def _finite_positive(value: Any, label: str) -> float:
    number = float(value)
    if not (number > 0 and number < float("inf")):
        raise ValueError(f"{label} must be finite and positive")
    return number


def project_game(
    game: dict[str, Any],
    ratings: dict[str, Any],
    *,
    season_weight: float = 0.80,
) -> dict[str, Any]:
    if not 0 <= season_weight <= 1:
        raise ValueError("season_weight must be between 0 and 1")
    teams = ratings.get("teams", [])
    by_name = {str(team["team"]).casefold(): team for team in teams}
    home_name, away_name = str(game["home_team"]), str(game["away_team"])
    try:
        home, away = by_name[home_name.casefold()], by_name[away_name.casefold()]
    except KeyError as exc:
        raise ValueError(f"team missing from ratings snapshot: {exc.args[0]}") from exc

    national = _finite_positive(ratings["method"]["national_average"], "national average")
    home_adv = float(ratings["method"].get("estimated_home_advantage_points_per_100", 0))
    def blend(team: dict[str, Any], season_key: str, recent_key: str) -> float:
        if season_key not in team or recent_key not in team or team[recent_key] is None:
            raise ValueError(f"{team['team']} missing {season_key}/{recent_key}")
        return season_weight * float(team[season_key]) + (1 - season_weight) * float(team[recent_key])

    home_off = blend(home, "adj_off", "recent5_off")
    home_def = blend(home, "adj_def", "recent5_def")
    away_off = blend(away, "adj_off", "recent5_off")
    away_def = blend(away, "adj_def", "recent5_def")
    pace = (_finite_positive(home["adj_tempo"], "home tempo")
            + _finite_positive(away["adj_tempo"], "away tempo")) / 2
    home_pp100 = home_off + national - away_def
    away_pp100 = away_off + national - home_def
    neutral = bool(game.get("neutral", False))
    venue_verified = bool(game.get("home_venue_verified", False))
    home_adv_applied = home_adv if (not neutral and venue_verified) else 0.0
    home_points = (home_pp100 + home_adv_applied) * pace / 100
    away_points = away_pp100 * pace / 100
    return {
        "home_team": home_name,
        "away_team": away_name,
        "projected_home_points": round(home_points, 2),
        "projected_away_points": round(away_points, 2),
        "projected_spread_home": round(home_points - away_points, 2),
        "projected_total": round(home_points + away_points, 2),
        "projected_pace": round(pace, 2),
        "season_weight": season_weight,
        "recent_weight": round(1 - season_weight, 2),
        "home_advantage_applied_per_100": round(home_adv_applied, 3),
        "neutral_site": neutral,
        "ratings_data_as_of": ratings.get("data_as_of"),
        "ratings_generated_at_utc": ratings.get("generated_at_utc"),
        "model_status": "baseline_unvalidated",
        "missing_player_availability": True,
    }
