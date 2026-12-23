"""Research-only market quote matching against baseline point projections.

This module does not estimate win probabilities, expected value, or betting
edges. It validates exact quote records, computes point differences from the
baseline projection, and emits a non-actionable watchlist. American prices are
validated but never copied into the output.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

try:
    from .schedule_reconcile import canonical_team
except ImportError:
    from schedule_reconcile import canonical_team


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("captured_at_utc is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("captured_at_utc must include a timezone")
    return parsed.astimezone(timezone.utc)


def _valid_american_odds(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        odds = int(value)
    except (TypeError, ValueError):
        return False
    return odds >= 100 or odds <= -100


def build_projection_watchlist(
    games: list[dict[str, Any]],
    quotes: list[dict[str, Any]],
    *,
    now: datetime,
    max_age_minutes: int = 30,
) -> dict[str, Any]:
    """Match validated spread/total quotes and rank absolute point gaps only."""
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    if max_age_minutes <= 0:
        raise ValueError("max_age_minutes must be positive")

    game_index = {
        (str(g.get("date")), canonical_team(g["home_team"]), canonical_team(g["away_team"])): g
        for g in games
        if g.get("date") and g.get("home_team") and g.get("away_team")
    }
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    seen: set[tuple[Any, ...]] = set()
    current = now.astimezone(timezone.utc)

    for position, quote in enumerate(quotes):
        label = str(quote.get("quote_id") or f"quote_{position + 1}")
        try:
            required = ("date", "home_team", "away_team", "market_type", "selection",
                        "sportsbook", "line", "american_odds", "captured_at_utc")
            missing = [key for key in required if quote.get(key) in (None, "")]
            if missing:
                raise ValueError("missing required fields: " + ", ".join(missing))
            market = str(quote["market_type"]).lower()
            if market not in {"spread", "total"}:
                raise ValueError("market_type must be spread or total")
            if not _valid_american_odds(quote["american_odds"]):
                raise ValueError("american_odds must be a valid nonzero American price")
            line = float(quote["line"])
            if not (-1000 < line < 1000):
                raise ValueError("line is outside the accepted range")
            captured = _parse_timestamp(quote["captured_at_utc"])
            age_seconds = (current - captured).total_seconds()
            if age_seconds < -60:
                raise ValueError("quote timestamp is in the future")
            if age_seconds > max_age_minutes * 60:
                raise ValueError("quote is stale")
            key = (str(quote["date"]), canonical_team(quote["home_team"]),
                   canonical_team(quote["away_team"]))
            game = game_index.get(key)
            if game is None:
                raise ValueError("quote did not match an eligible projected game")
            if game.get("model_status") != "baseline_unvalidated":
                raise ValueError("game projection is not the expected baseline model")
            selection = str(quote["selection"]).strip()
            if not selection:
                raise ValueError("selection is required")
            if market == "spread":
                if canonical_team(selection) == canonical_team(game["home_team"]):
                    model_side_margin = float(game["projected_spread_home"])
                elif canonical_team(selection) == canonical_team(game["away_team"]):
                    model_side_margin = -float(game["projected_spread_home"])
                else:
                    raise ValueError("spread selection did not match either game team")
                gap = model_side_margin + line
            elif selection.casefold() == "over":
                gap = float(game["projected_total"]) - line
            elif selection.casefold() == "under":
                gap = line - float(game["projected_total"])
            else:
                raise ValueError("total selection must be Over or Under")
            identity = (key, market, selection.casefold(), str(quote["sportsbook"]).casefold(), line)
            if identity in seen:
                raise ValueError("duplicate sportsbook market line")
            seen.add(identity)
            accepted.append({
                "quote_id": label,
                "date": key[0],
                "home_team": game["home_team"],
                "away_team": game["away_team"],
                "market_type": market,
                "selection": selection,
                "sportsbook": str(quote["sportsbook"]),
                "market_line": line,
                "projection_gap_points": round(gap, 2),
                "absolute_projection_gap_points": round(abs(gap), 2),
                "quote_age_seconds": round(max(0, age_seconds), 1),
                "status": "RESEARCH_ONLY_NOT_A_BET",
            })
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append({"quote_id": label, "reason": str(exc)})

    accepted.sort(key=lambda item: (-item["absolute_projection_gap_points"],
                                    item["date"], item["away_team"], item["market_type"]))
    return {
        "schema_version": 1,
        "report_type": "baseline_projection_market_watchlist",
        "generated_at_utc": current.isoformat(),
        "accepted_quotes": len(accepted),
        "rejected_quotes": len(rejected),
        "candidates": accepted,
        "rejected": rejected,
        "ranking_basis": "absolute point gap between unvalidated baseline projection and supplied market line",
        "probability_model_used": False,
        "expected_value_calculated": False,
        "official_picks_created": False,
        "raw_odds_retained": False,
        "warning": "Research-only diagnostics. Projection gaps are not calibrated probabilities, expected value, or validated betting edges.",
    }
