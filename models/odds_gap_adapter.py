"""Strict, in-memory normalization of The Odds Gap NCAAB widget quotes.

No raw odds are persisted or printed. A quote is eligible only when its
source-updated timestamp is fresh and its game maps unambiguously to the
official schedule by both teams and scheduled start time.
"""
from __future__ import annotations
from datetime import datetime, timezone
import re
import unicodedata
from typing import Any

from market_quotes import validate_quote, choose_quote

def _parse_time(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp missing")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(timezone.utc)

def _team_key(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", text.casefold())

def _team_alias_matches(widget_name: Any, schedule_name: Any) -> bool:
    """Allow a schedule name plus a short mascot suffix; do not use fuzzy substrings."""
    def tokens(value):
        text = unicodedata.normalize("NFKD", str(value or ""))
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        words = re.findall(r"[a-z0-9]+", text.casefold())
        return ["state" if word == "st" else word for word in words]
    widget = tokens(widget_name)
    schedule = tokens(schedule_name)
    if not widget or not schedule:
        return False
    if widget == schedule:
        return True

    # Explicit public-widget/schedule naming variants. Keep these narrowly
    # scoped rather than introducing fuzzy substring matching.
    alias_groups = (
        (["arkansas", "little", "rock"], ["little", "rock"]),
        (["purdue", "fort", "wayne"], ["fort", "wayne"]),
    )
    for left, right in alias_groups:
        variants = (left, right)
        widget_matches = any(
            len(widget) >= len(alias) and widget[:len(alias)] == alias
            for alias in variants
        )
        schedule_matches = any(
            len(schedule) >= len(alias) and schedule[:len(alias)] == alias
            for alias in variants
        )
        if widget_matches and schedule_matches:
            return True

    return (
        len(widget) > len(schedule)
        and len(widget) - len(schedule) <= 3
        and widget[:len(schedule)] == schedule
    )

def _book_key(value: Any) -> str:
    key = re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())
    for alias, normalized in (
        ("draftkings", "draftkings"), ("fanduel", "fanduel"),
        ("betmgm", "betmgm"), ("caesars", "caesars"),
        ("consensus", "consensus"),
    ):
        if key.startswith(alias):
            return normalized
    return "other"

def _schedule_start(row: dict) -> datetime:
    value = row.get("tip_time_et") or row.get("commence_time")
    return _parse_time(value)

def _widget_start(row: dict) -> datetime:
    return _parse_time(row.get("commence_time"))

def match_event(widget_game: dict, schedule_rows: list[dict], tolerance_minutes: int = 15) -> dict | None:
    """Match both team names and tip time; reject ambiguous or incomplete matches."""
    home = _team_key(widget_game.get("home"))
    away = _team_key(widget_game.get("away"))
    if not home or not away:
        return None
    try:
        start = _widget_start(widget_game)
    except (TypeError, ValueError):
        return None
    matches = []
    for row in schedule_rows:
        if row.get("status") not in {"scheduled", "in_progress"}:
            continue
        home_matches = any(_team_alias_matches(widget_game.get("home"), row.get(key))
                           for key in ("home_team", "home_display_name"))
        away_matches = any(_team_alias_matches(widget_game.get("away"), row.get(key))
                           for key in ("away_team", "away_display_name"))
        if not home_matches or not away_matches:
            continue
        try:
            delta = abs((_schedule_start(row) - start).total_seconds()) / 60
        except (TypeError, ValueError):
            continue
        if delta <= tolerance_minutes:
            matches.append(row)
    return matches[0] if len(matches) == 1 else None

def normalize_widget_quotes(payload: dict, market: str, schedule_rows: list[dict],
                            now: datetime | None = None, max_age_minutes: int = 20) -> dict:
    if market not in {"spread", "total"}:
        raise ValueError("market must be spread or total")
    if not isinstance(payload, dict) or not isinstance(payload.get("games"), list):
        raise ValueError("widget payload must contain games array")
    source_time = _parse_time(payload.get("last_updated"))
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must include timezone")
    age_minutes = (current.astimezone(timezone.utc) - source_time).total_seconds() / 60
    quotes, matched_games, unmatched_games, invalid_games = [], 0, 0, 0
    unmatched_matchups = []
    nearby_schedule_candidates = []
    for game in payload["games"]:
        if not isinstance(game, dict):
            invalid_games += 1
            continue
        event = match_event(game, schedule_rows)
        if event is None:
            unmatched_games += 1
            if len(unmatched_matchups) < 10:
                unmatched_matchups.append({
                    "home": str(game.get("home") or ""),
                    "away": str(game.get("away") or ""),
                    "commence_time": game.get("commence_time"),
                })
                try:
                    widget_start = _widget_start(game)
                    nearby = []
                    for candidate in schedule_rows:
                        try:
                            delta = abs((_schedule_start(candidate) - widget_start).total_seconds()) / 60
                        except (TypeError, ValueError):
                            continue
                        if delta <= 120:
                            nearby.append({
                                "home_team": candidate.get("home_team"),
                                "away_team": candidate.get("away_team"),
                                "home_display_name": candidate.get("home_display_name"),
                                "away_display_name": candidate.get("away_display_name"),
                                "tip_time": candidate.get("tip_time_et") or candidate.get("commence_time"),
                                "status": candidate.get("status"),
                                "start_delta_minutes": round(delta, 1),
                            })
                    nearby_schedule_candidates.append({
                        "widget_home": str(game.get("home") or ""),
                        "widget_away": str(game.get("away") or ""),
                        "candidates": sorted(nearby, key=lambda item: item["start_delta_minutes"])[:3],
                    })
                except (TypeError, ValueError):
                    pass
            continue
        matched_games += 1
        sides = (("home_best", str(event["home_team"])), ("away_best", str(event["away_team"]))) if market == "spread" else (("over_best", "Over"), ("under_best", "Under"))
        for key, selection in sides:
            best = game.get(key)
            if not isinstance(best, dict):
                continue
            try:
                line = best["line"]
                odds = best["odds"]
                book = _book_key(best.get("label"))
                quote = validate_quote({
                    "event_id": str(event["event_id"]),
                    "market": market,
                    "selection": selection,
                    "book": book,
                    "line": line,
                    "odds": odds,
                    "captured_at": source_time.isoformat(),
                    "timestamp_basis": "provider_updated_at",
                    "source": "the_odds_gap_public_widget",
                })
                quotes.append(quote)
            except (KeyError, TypeError, ValueError):
                invalid_games += 1
    eligible = [q for q in quotes if 0 <= age_minutes <= max_age_minutes]
    return {
        "market": market,
        "source_updated_at": source_time.isoformat(),
        "source_age_minutes": round(age_minutes, 2),
        "max_age_minutes": max_age_minutes,
        "widget_games": len(payload["games"]),
        "schedule_games_matched": matched_games,
        "unmatched_games": unmatched_games,
        "unmatched_matchups": unmatched_matchups,
        "nearby_schedule_candidates": nearby_schedule_candidates,
        "invalid_quote_sides": invalid_games,
        "normalized_quote_sides": len(quotes),
        "fresh_quote_sides": len(eligible),
        "stale": age_minutes > max_age_minutes or age_minutes < 0,
        "quotes": quotes,
    }

def choose_exact_widget_quote(report: dict, market: str, event_id: str,
                              selection: str, line: float,
                              now: datetime | None = None) -> dict | None:
    return choose_quote(report.get("quotes", []), market, now=now,
                        max_age_minutes=report.get("max_age_minutes", 20),
                        event_id=event_id, selection=selection, line=line)
