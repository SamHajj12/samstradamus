"""Normalize and rank externally observed college-basketball market quotes.

This module validates supplied quotes. It does not scrape sportsbooks or
manufacture prices, probabilities, consensus lines, or recommendations.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

BOOK_PRIORITY = {
    "draftkings": 0,
    "fanduel": 1,
    "betmgm": 2,
    "caesars": 3,
    "consensus": 4,\n    "other": 5,
}


def _parse_time(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("captured_at must be an ISO-8601 timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("captured_at must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate_quote(quote: dict[str, Any]) -> dict[str, Any]:
    """Return a normalized quote or raise ValueError for incomplete data."""
    required = ("event_id", "market", "book", "line", "odds", "captured_at")
    missing = [key for key in required if quote.get(key) is None]
    if missing:
        raise ValueError(f"quote missing required fields: {', '.join(missing)}")
    if not str(quote["event_id"]).strip():
        raise ValueError("event_id must be nonempty")
    market = str(quote["market"]).strip().lower()
    book = str(quote["book"]).strip().lower()
    if market not in {"spread", "total"}:
        raise ValueError("market must be spread or total")
    if book not in BOOK_PRIORITY:
        raise ValueError(f"unsupported book: {book}")
    selection = str(quote.get("selection", "")).strip()
    if not selection:
        raise ValueError(f"{market} quote requires a selection/side")
    if market == "total" and selection.lower() not in {"over", "under"}:
        raise ValueError("total selection must be Over or Under")
    try:
        line = float(quote["line"])
        odds_value = float(quote["odds"])
        if not odds_value.is_integer():
            raise ValueError("odds must be an integer American price")
        odds = int(odds_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("line must be numeric and odds must be American odds") from exc
    if not math.isfinite(line):
        raise ValueError("line must be finite")
    if odds == 0 or not -10000 <= odds <= 10000:
        raise ValueError("odds must be valid nonzero American odds")
    if market == "total" and line <= 0:
        raise ValueError("total line must be positive")
    captured = _parse_time(str(quote["captured_at"]))
    return {
        **quote,
        "event_id": str(quote["event_id"]).strip(),
        "market": market,
        "book": book,
        "selection": selection,
        "line": line,
        "odds": odds,
        "captured_at": captured.isoformat().replace("+00:00", "Z"),
        "_captured_dt": captured,
    }


def choose_quote(
    quotes: list[dict[str, Any]],
    market: str,
    *,
    now: datetime | None = None,
    max_age_minutes: int = 20,
    event_id: str | None = None,
    selection: str | None = None,
    line: float | None = None,
) -> dict[str, Any] | None:
    """Choose a fresh quote for one exact event/market/side/line.

    Freshness is applied before book preference. If selection is omitted and
    the supplied quotes contain multiple sides, no quote is selected.
    """
    if market not in {"spread", "total"}:
        raise ValueError("market must be spread or total")
    if max_age_minutes < 0:
        raise ValueError("max_age_minutes must be nonnegative")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must include a timezone")
    current = current.astimezone(timezone.utc)
    valid = []
    for raw in quotes:
        try:
            quote = validate_quote(raw)
        except (ValueError, TypeError):
            continue
        age = (current - quote["_captured_dt"]).total_seconds() / 60
        if (quote.get("timestamp_basis") != "retrieved_at_only"\n                and quote["market"] == market and 0 <= age <= max_age_minutes
                and (event_id is None or quote["event_id"] == str(event_id))
                and (selection is None or quote["selection"].casefold() == selection.casefold())
                and (line is None or quote["line"] == float(line))):
            valid.append(quote)
    if selection is None and len({q["selection"].casefold() for q in valid}) > 1:
        return None
    if not valid:
        return None
    valid.sort(key=lambda q: (BOOK_PRIORITY[q["book"]], -q["_captured_dt"].timestamp()))
    selected = dict(valid[0])
    selected.pop("_captured_dt", None)
    return selected
