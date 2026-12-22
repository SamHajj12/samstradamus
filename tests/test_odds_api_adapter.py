import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models"))
sys.path.insert(0, str(ROOT / "scripts"))

from odds_api_adapter import normalize_events
from fetch_odds_api_quotes import eastern_day_window_utc
from summarize_market_quotes import build_summary


NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)


def sample():
    return [{
        "id": "odds-event-1",
        "sport_key": "basketball_ncaab",
        "commence_time": "2026-12-22T23:00:00Z",
        "home_team": "Home University",
        "away_team": "Away College",
        "bookmakers": [
            {
                "key": "draftkings",
                "title": "DraftKings",
                "last_update": "2026-12-22T17:55:00Z",
                "markets": [
                    {"key": "spreads", "last_update": "2026-12-22T17:56:00Z",
                     "outcomes": [
                         {"name": "Home University", "price": -110, "point": -4.5},
                         {"name": "Away College", "price": -110, "point": 4.5},
                     ]},
                    {"key": "totals", "last_update": "2026-12-22T17:56:00Z",
                     "outcomes": [
                         {"name": "Over", "price": -112, "point": 141.5},
                         {"name": "Under", "price": -108, "point": 141.5},
                     ]},
                ],
            },
            {
                "key": "fanduel",
                "title": "FanDuel",
                "last_update": "2026-12-22T17:57:00Z",
                "markets": [
                    {"key": "spreads", "outcomes": [
                        {"name": "Home University", "price": -105, "point": -4.5},
                    ]},
                ],
            },
            {
                "key": "unknownbook",
                "last_update": "2026-12-22T17:57:00Z",
                "markets": [
                    {"key": "spreads", "outcomes": [
                        {"name": "Home University", "price": -105, "point": -4.5},
                    ]},
                ],
            },
        ],
    }]


class OddsApiAdapterTests(unittest.TestCase):
    def test_normalizes_spreads_totals_and_alternates(self):
        rows = normalize_events(sample(), retrieved_at=NOW)
        self.assertEqual(len(rows), 5)
        self.assertEqual({q["market"] for q in rows}, {"spread", "total"})
        self.assertEqual({q["book"] for q in rows}, {"draftkings", "fanduel"})

    def test_uses_market_timestamp_and_preserves_event_identity(self):
        rows = normalize_events(sample(), retrieved_at=NOW)
        quote = next(q for q in rows if q["market"] == "total" and q["selection"] == "Over")
        self.assertEqual(quote["event_id"], "odds-event-1")
        self.assertEqual(quote["captured_at"], "2026-12-22T17:56:00Z")
        self.assertEqual(quote["retrieved_at_utc"], "2026-12-22T18:00:00Z")

    def test_market_timestamp_falls_back_to_book_timestamp(self):
        rows = normalize_events(sample(), retrieved_at=NOW)
        fd = next(q for q in rows if q["book"] == "fanduel")
        self.assertEqual(fd["captured_at"], "2026-12-22T17:57:00Z")

    def test_rejects_invalid_payload(self):
        with self.assertRaises(ValueError):
            normalize_events({"events": []}, retrieved_at=NOW)

    def test_eastern_date_windows_handle_dst(self):
        winter_start, winter_end = eastern_day_window_utc("2026-12-22")
        summer_start, summer_end = eastern_day_window_utc("2026-07-01")
        self.assertEqual(winter_start, "2026-12-22T05:00:00Z")
        self.assertEqual(winter_end, "2026-12-23T05:00:00Z")
        self.assertEqual(summer_start, "2026-07-01T04:00:00Z")
        self.assertEqual(summer_end, "2026-07-02T04:00:00Z")

    def test_summary_reports_counts_without_exposing_prices(self):
        payload = {
            "provider": "The Odds API V4", "date_et": "2026-12-22",
            "event_count": 1, "credits_used": "2", "credits_remaining": "498",
            "quotes": normalize_events(sample(), retrieved_at=NOW),
        }
        summary = build_summary(payload, now=NOW)
        self.assertIn("Validated quote rows: 5", summary)
        self.assertIn("DraftKings", summary)
        self.assertNotIn("-112", summary)
        self.assertNotIn("141.5", summary)


if __name__ == "__main__":
    unittest.main()
