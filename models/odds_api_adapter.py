"""Normalize The Odds API V4 NCAAB odds into Samstradamus quote records."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from market_quotes import BOOK_PRIORITY, validate_quote

MARKET_KEYS = {"spreads": "spread", "totals": "total"}


def normalize_events(
    payload: Any,
    *,
    retrieved_at: datetime | None = None,
) -> list[dict[str, Any]]:
    """Convert provider event/book/market/outcome rows to validated quotes."""
    if not isinstance(payload, list):
        raise ValueError("The Odds API response must be a JSON array")
    current = retrieved_at or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("retrieved_at must include a timezone")
    retrieved = current.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    quotes: list[dict[str, Any]] = []

    for event in payload:
        if not isinstance(event, dict) or not event.get("id"):
            continue
        for bookmaker in event.get("bookmakers") or []:
            if not isinstance(bookmaker, dict):
                continue
            book = str(bookmaker.get("key") or "").strip().lower()
            if book not in BOOK_PRIORITY or book == "consensus":
                continue
            for market in bookmaker.get("markets") or []:
                if not isinstance(market, dict):
                    continue
                market_name = MARKET_KEYS.get(str(market.get("key") or "").lower())
                if not market_name:
                    continue
                captured_at = market.get("last_update") or bookmaker.get("last_update")
                if not captured_at:
                    continue
                for outcome in market.get("outcomes") or []:
                    if not isinstance(outcome, dict):
                        continue
                    if outcome.get("point") is None or outcome.get("price") is None:
                        continue
                    quote = {
                        "event_id": str(event["id"]),
                        "provider": "the_odds_api",
                        "provider_event_date": event.get("commence_time"),
                        "home_team": event.get("home_team"),
                        "away_team": event.get("away_team"),
                        "market": market_name,
                        "selection": outcome.get("name"),
                        "book": book,
                        "line": outcome.get("point"),
                        "odds": outcome.get("price"),
                        "captured_at": captured_at,
                        "retrieved_at_utc": retrieved,
                    }
                    try:
                        normalized = validate_quote(quote)
                    except (TypeError, ValueError):
                        continue
                    normalized.pop("_captured_dt", None)
                    quotes.append(normalized)
    return quotes
