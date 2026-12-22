#!/usr/bin/env python3
"""Write a sanitized quote-coverage summary without publishing raw price rows."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path


def build_summary(payload: dict, *, now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must include a timezone")
    quotes = payload.get("quotes") or []
    books = Counter(str(q.get("book", "unknown")) for q in quotes)
    markets = Counter(str(q.get("market", "unknown")) for q in quotes)
    stale = 0
    invalid_time = 0
    for quote in quotes:
        try:
            stamp = datetime.fromisoformat(str(quote["captured_at"]).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("timezone missing")
            age = (current.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds() / 60
            if age < 0 or age > 20:
                stale += 1
        except (KeyError, TypeError, ValueError):
            invalid_time += 1

    lines = [
        f"## NCAA market quote snapshot — {payload.get('date_et', 'unknown date')} ET",
        "",
        f"- Provider: {payload.get('provider', 'unknown')}",
        f"- Events returned: {payload.get('event_count', 0)}",
        f"- Validated quote rows: {len(quotes)}",
        f"- Quotes older than 20 minutes or future-dated: {stale}",
        f"- Quotes with invalid timestamps: {invalid_time}",
        f"- Credits used: {payload.get('credits_used') or 'not reported'}",
        f"- Credits remaining: {payload.get('credits_remaining') or 'not reported'}",
        "",
        "### Coverage counts (no raw prices)",
        "",
        "| Book | Quote rows |",
        "|---|---:|",
    ]
    labels = {"draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "caesars": "Caesars", "consensus": "Consensus"}\n    lines.extend(f"| {labels.get(book, book)} | {count} |" for book, count in sorted(books.items()))
    lines.extend(["", "| Market | Quote rows |", "|---|---:|"])
    lines.extend(f"| {market} | {count} |" for market, count in sorted(markets.items()))
    lines.extend([
        "",
        "Raw quote rows were not uploaded or committed. Missing or stale prices are not eligible for wagers.",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/market-quotes.json")
    parser.add_argument("--delete-input", action="store_true")
    args = parser.parse_args()
    path = Path(args.input)
    payload = json.loads(path.read_text(encoding="utf-8"))
    summary = build_summary(payload)
    print(summary)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    if args.delete_input:
        path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
