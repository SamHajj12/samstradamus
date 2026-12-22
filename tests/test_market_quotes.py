import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from market_quotes import choose_quote, validate_quote


NOW = datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc)


def quote(book, captured="2026-12-21T15:59:00Z", market="spread", **extra):
    row = {"event_id": "game-1", "market": market, "book": book,
           "line": -3.5 if market == "spread" else 145.5,
           "odds": -110, "captured_at": captured,
           "selection": "Home" if market == "spread" else "Over"}
    row.update(extra)
    return row


class MarketQuoteTests(unittest.TestCase):
    def test_draftkings_preferred_when_fresh(self):
        chosen = choose_quote([quote("fanduel"), quote("draftkings")], "spread", now=NOW)
        self.assertEqual(chosen["book"], "draftkings")

    def test_fresh_alternate_beats_stale_draftkings(self):
        chosen = choose_quote([
            quote("draftkings", "2026-12-21T15:30:00Z"),
            quote("fanduel", "2026-12-21T15:59:00Z"),
        ], "spread", now=NOW, max_age_minutes=20)
        self.assertEqual(chosen["book"], "fanduel")

    def test_newest_quote_wins_within_same_book(self):
        chosen = choose_quote([
            quote("draftkings", "2026-12-21T15:57:00Z", odds=-108),
            quote("draftkings", "2026-12-21T15:59:00Z", odds=-112),
        ], "spread", now=NOW)
        self.assertEqual(chosen["odds"], -112)

    def test_market_is_not_crossed(self):
        self.assertIsNone(choose_quote([quote("draftkings", market="total")],
                                       "spread", now=NOW))

    def test_quote_selection_can_be_scoped_to_event(self):
        other = quote("draftkings", event_id="game-2")
        target = quote("fanduel", event_id="game-1")
        chosen = choose_quote([other, target], "spread", now=NOW, event_id="game-1")
        self.assertEqual(chosen["book"], "fanduel")
        self.assertEqual(chosen["event_id"], "game-1")

    def test_total_side_and_line_can_be_selected_exactly(self):
        rows = [
            quote("draftkings", market="total", selection="Over", line=145.5),
            quote("fanduel", market="total", selection="Under", line=145.5),
        ]
        chosen = choose_quote(rows, "total", now=NOW, selection="Under", line=145.5)
        self.assertEqual(chosen["selection"], "Under")
        self.assertEqual(chosen["book"], "fanduel")

    def test_ambiguous_two_sided_market_is_not_arbitrarily_selected(self):
        rows = [
            quote("draftkings", market="total", selection="Over"),
            quote("fanduel", market="total", selection="Under"),
        ]
        self.assertIsNone(choose_quote(rows, "total", now=NOW))

    def test_missing_market_returns_none(self):
        self.assertIsNone(choose_quote([], "total", now=NOW))

    def test_rejects_nonfinite_line_and_fractional_odds(self):
        with self.assertRaises(ValueError):
            validate_quote(quote("draftkings", line=float("nan")))
        with self.assertRaises(ValueError):
            validate_quote(quote("draftkings", odds=-110.5))

    def test_rejects_empty_event_id(self):
        with self.assertRaises(ValueError):
            validate_quote(quote("draftkings", event_id=" "))

    def test_rejects_timezone_free_timestamp(self):
        with self.assertRaises(ValueError):
            validate_quote(quote("draftkings", "2026-12-21T15:59:00"))

    def test_spread_requires_selection(self):
        row = quote("draftkings")
        row.pop("selection")
        with self.assertRaises(ValueError):
            validate_quote(row)

    def test_total_requires_over_or_under(self):
        row = quote("draftkings", market="total")
        row.pop("selection")
        with self.assertRaises(ValueError):
            validate_quote(row)


if __name__ == "__main__":
    unittest.main()
