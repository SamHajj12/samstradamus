"""Normalize publicly accessible ESPN men's college basketball odds records.

ESPN's Core API odds collection contains one $ref per provider. The resolved
provider record uses camelCase fields (provider, spread, overUnder, etc.).
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
import re
from market_quotes import validate_quote

CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball"

def _american(value: Any):
    try:
        number = float(str(value).strip().replace("+", ""))
        return int(number) if number.is_integer() and number != 0 and abs(number) <= 10000 else None
    except (TypeError, ValueError):
        return None

def _book(record):
    provider = record.get("provider") or {}
    name = record.get("provider_name") or provider.get("name")
    name = str(name or "").strip()
    key = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")
    aliases = {
        "draft_kings": "draftkings", "draftkings": "draftkings",
        "fan_duel": "fanduel", "fanduel": "fanduel",
        "bet_mgm": "betmgm", "betmgm": "betmgm",
        "caesars": "caesars", "consensus": "consensus",
    }
    return aliases.get(key, "other"), name or "Unknown ESPN provider"

def _first(*values):
    return next((value for value in values if value is not None), None)

def normalize_provider_record(record, *, event_id, home_team, away_team, retrieved_at):
    if retrieved_at.tzinfo is None:
        raise ValueError("retrieved_at must include timezone")
    book, provider_name = _book(record)
    provider_stamp = _first(record.get("lastModified"), record.get("last_modified"),
        record.get("lastUpdate"), record.get("last_update"),
        record.get("updated_at"), record.get("update_time"))
    stamp = provider_stamp or retrieved_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    basis = "provider_updated_at" if provider_stamp else "retrieved_at_only"
    retrieved = retrieved_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    home_odds = record.get("homeTeamOdds") or record.get("home_team_odds") or {}
    away_odds = record.get("awayTeamOdds") or record.get("away_team_odds") or {}
    spread = _first(record.get("spread"), record.get("current_spread_value"))
    # ESPN's spread is from the home team's perspective: negative favors home.
    home_line = _first(home_odds.get("currentPointSpread"), home_odds.get("pointSpread"),
                       home_odds.get("spread"), spread)
    away_line = _first(away_odds.get("currentPointSpread"), away_odds.get("pointSpread"),
                       away_odds.get("spread"), -float(spread) if spread is not None else None)
    total = _first(record.get("overUnder"), record.get("over_under"),
                   record.get("current_total_value"))
    home_price = _first(home_odds.get("spreadOdds"), home_odds.get("currentSpreadAmerican"),
                        record.get("home_team_odds_spread_odds"))
    away_price = _first(away_odds.get("spreadOdds"), away_odds.get("currentSpreadAmerican"),
                        record.get("away_team_odds_spread_odds"))
    over_price = _first(record.get("overOdds"), record.get("over_odds"),
                        record.get("current_over_american"))
    under_price = _first(record.get("underOdds"), record.get("under_odds"),
                         record.get("current_under_american"))

    def make(market, selection, line, price):
        odds = _american(price)
        if line is None or odds is None:
            return None
        raw = {
            "event_id": str(event_id), "provider": "espn_public_core_api",
            "provider_name": provider_name, "market": market,
            "selection": selection, "book": book, "line": line,
            "odds": odds, "captured_at": stamp,
            "timestamp_basis": basis, "retrieved_at_utc": retrieved,
            "home_team": home_team, "away_team": away_team,
        }
        try:
            result = validate_quote(raw)
        except (TypeError, ValueError):
            return None
        result.pop("_captured_dt", None)
        return result

    rows = [
        make("spread", home_team, home_line, home_price),
        make("spread", away_team, away_line, away_price),
        make("total", "Over", total, over_price),
        make("total", "Under", total, under_price),
    ]
    return [row for row in rows if row]

def _resolve_item(item, session):
    if any(key in item for key in ("provider", "provider_name", "overUnder", "spread")):
        return item
    ref = item.get("$ref") or item.get("ref")
    if not ref:
        return None
    response = session.get(ref, timeout=25)
    response.raise_for_status()
    value = response.json()
    return value if isinstance(value, dict) else None

def normalize_odds_collection(payload, *, event_id, home_team, away_team, retrieved_at, session):
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("ESPN odds collection must contain an items array")
    rows = []
    for item in payload["items"]:
        if not isinstance(item, dict):
            continue
        record = _resolve_item(item, session)
        if record:
            rows.extend(normalize_provider_record(
                record, event_id=event_id, home_team=home_team,
                away_team=away_team, retrieved_at=retrieved_at))
    return rows
