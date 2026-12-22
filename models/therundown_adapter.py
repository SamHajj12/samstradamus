"""Normalize TheRundown V2 NCAAB main-line quotes into Samstradamus schema.

This adapter only transforms supplied API data. It does not create prices,
probabilities, consensus lines, or recommendations.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from market_quotes import validate_quote

AFFILIATE_BOOKS = {
    "19": "draftkings",
    "23": "fanduel",
    "22": "betmgm",
    "35": "caesars",
}
MARKET_IDS = {"2": "spread", "3": "total"}


def normalize_events(
    payload: dict[str, Any],
    *,
    retrieved_at: datetime | None = None,
    allowed_books: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Return validated, open, full-game main-line quotes.

    The book's own updated_at is retained as captured_at. retrieved_at is
    separately recorded and must never be substituted for the book timestamp.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError("TheRundown response must contain an events array")
    current = retrieved_at or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("retrieved_at must include a timezone")
    retrieved = current.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    books = allowed_books or AFFILIATE_BOOKS
    quotes: list[dict[str, Any]] = []

    for event in payload["events"]:
        if not isinstance(event, dict) or not event.get("event_id"):
            continue
        event_id = str(event["event_id"])
        event_date = event.get("event_date")
        for market in event.get("markets") or []:
            if not isinstance(market, dict):
                continue
            market_id = str(market.get("market_id", market.get("id", "")))
            market_name = MARKET_IDS.get(market_id)
            if not market_name:
                continue
            if market.get("period_id", 0) not in (0, "0", None):
                continue

            for participant in market.get("participants") or []:
                if not isinstance(participant, dict):
                    continue
                selection = str(participant.get("name") or "").strip()
                if not selection:
                    continue
                for line in participant.get("lines") or []:
                    if not isinstance(line, dict) or line.get("value") is None:
                        continue
                    try:
                        line_value = float(line["value"])
                    except (TypeError, ValueError):
                        continue
                    for affiliate_id, raw_price in (line.get("prices") or {}).items():
                        book = books.get(str(affiliate_id))
                        if not book or not isinstance(raw_price, dict):
                            continue
                        if raw_price.get("closed_at"):
                            continue
                        if raw_price.get("is_main_line") is False:
                            continue
                        if raw_price.get("price") is None or not raw_price.get("updated_at"):
                            continue
                        quote = {
                            "event_id": event_id,
                            "provider": "therundown",
                            "provider_event_date": event_date,
                            "market": market_name,
                            "selection": selection,
                            "book": book,
                            "line": line_value,
                            "odds": raw_price["price"],
                            "captured_at": raw_price["updated_at"],
                            "retrieved_at_utc": retrieved,
                            "provider_line_id": line.get("id"),
                            "provider_price_id": raw_price.get("id"),
                            "provider_affiliate_id": str(affiliate_id),
                        }
                        try:
                            normalized = validate_quote(quote)
                        except (TypeError, ValueError):
                            continue
                        normalized.pop("_captured_dt", None)
                        quotes.append(normalized)
    return quotes
