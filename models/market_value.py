"""Rank independently priced spread and total candidates from model probabilities.

Probabilities must come from a separately tested distribution model. This
module does not manufacture a probability from a point projection.
"""
from __future__ import annotations

from typing import Any
import math


def price_value(prob_win: float, prob_loss: float, american_odds: int) -> dict[str, float]:
    if american_odds == 0:
        raise ValueError("American odds cannot be zero")
    if not math.isfinite(prob_win) or not math.isfinite(prob_loss):
        raise ValueError("probabilities must be finite")
    if not 0 <= prob_win <= 1 or not 0 <= prob_loss <= 1:
        raise ValueError("probabilities must be between 0 and 1")
    if prob_win + prob_loss > 1.000001:
        raise ValueError("win and loss probabilities cannot sum above 1")
    profit_per_risk = (100 / abs(american_odds)) if american_odds < 0 else (american_odds / 100)
    break_even = 1 / (1 + profit_per_risk)
    ev = prob_win * profit_per_risk - prob_loss
    return {
        "break_even_probability": round(break_even, 6),
        "win_probability": round(prob_win, 6),
        "loss_probability": round(prob_loss, 6),
        "push_probability": round(max(0.0, 1 - prob_win - prob_loss), 6),
        "edge_vs_break_even": round(prob_win - break_even, 6),
        "ev_per_unit_risked": round(ev, 6),
    }


def rank_candidates(
    candidates: list[dict[str, Any]],
    *,
    minimum_ev: float = 0.0,
) -> dict[str, Any]:
    """Rank markets independently; require exact event, side and line quote match."""
    if minimum_ev < 0:
        raise ValueError("minimum_ev must be nonnegative")
    ranked: dict[str, list[dict[str, Any]]] = {"spread": [], "total": []}
    rejected = []
    for candidate in candidates:
        market = candidate.get("market")
        if market not in ranked:
            rejected.append({"candidate": candidate, "reason": "unsupported market"})
            continue
        quote = candidate.get("quote")
        if not isinstance(quote, dict) or not quote.get("book") or not quote.get("captured_at"):
            rejected.append({"candidate": candidate, "reason": "missing traceable priced quote"})
            continue
        try:
            quote_line = float(quote.get("line"))
            candidate_line = float(candidate.get("line"))
        except (TypeError, ValueError):
            rejected.append({"candidate": candidate, "reason": "candidate or quote line missing/invalid"})
            continue
        selection = str(candidate.get("selection", "")).strip()
        quote_selection = str(quote.get("selection", "")).strip()
        if (quote.get("market") != market or quote.get("odds") is None
                or not quote.get("event_id")
                or str(quote.get("event_id")) != str(candidate.get("event_id", ""))
                or not selection or selection.casefold() != quote_selection.casefold()
                or quote_line != candidate_line):
            rejected.append({"candidate": candidate, "reason": "quote does not match candidate event/market/side/line"})
            continue
        try:
            value = price_value(float(candidate["prob_win"]),
                                float(candidate["prob_loss"]), int(quote["odds"]))
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append({"candidate": candidate, "reason": str(exc)})
            continue
        result = {**candidate, "value": value}
        if value["ev_per_unit_risked"] >= minimum_ev:
            ranked[market].append(result)
        else:
            rejected.append({"candidate": candidate, "reason": "below minimum expected value"})
    for market in ranked:
        ranked[market].sort(
            key=lambda item: (item["value"]["ev_per_unit_risked"],
                              item["value"]["edge_vs_break_even"]),
            reverse=True,
        )
    return {
        "ranked_spreads": ranked["spread"],
        "ranked_totals": ranked["total"],
        "top_spread": ranked["spread"][0] if ranked["spread"] else None,
        "top_total": ranked["total"][0] if ranked["total"] else None,
        "rejected": rejected,
        "selection_limit": "At most one spread and one total; no forced wager.",
    }
