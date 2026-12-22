import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models"))
sys.path.insert(0, str(ROOT / "scripts"))

from therundown_adapter import normalize_events
from fetch_market_quotes import eastern_offset_minutes


NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)


def payload():
    return {
        "events": [{
            "event_id": "event-123",
            "event_date": "2026-12-22T23:00:00Z",
            "markets": [
                {
                    "market_id": 2, "period_id": 0, "name": "spread",
                    "participants": [
                        {"name": "Home Team", "lines": [{
                            "id": "spread-home",
                            "value": "-4.5",
                            "prices": {
                                "19": {"price": -110, "updated_at": "2026-12-22T17:55:00Z", "is_main_line": True},
                                "23": {"price": -108, "updated_at": "2026-12-22T17:56:00Z", "is_main_line": True},
                                "35": {"price": -110, "updated_at": "2026-12-22T17:56:00Z", "is_main_line": True},
                                "99": {"price": -105, "updated_at": "2026-12-22T17:56:00Z", "is_main_line": True},
                                "22": {"price": -110, "updated_at": "2026-12-22T17:55:00Z", "closed_at": "2026-12-22T17:57:00Z"},
                            },
                        }]},
                    ],
                },
                {
                    "market_id": 3, "period_id": 0, "name": "total",
                    "participants": [
                        {"name": "Over", "lines": [{
                            "id": "total-over", "value": "141.5",
                            "prices": {"19": {"price": -112, "updated_at": "2026-12-22T17:55:00Z"}},
                        }]},
                        {"name": "Under", "lines": [{
                            "id": "total-under", "value": "141.5",
                            "prices": {"19": {"price": -108, "updated_at": "2026-12-22T17:55:00Z"}},
                        }]},
                    ],
                },
                {
                    "market_id": 5, "period_id": 1, "name": "first_half_spread",
                    "participants": [
                        {"name": "Home Team", "lines": [{
                            "value": "-2.5", "prices": {"19": {"price": -110, "updated_at": "2026-12-22T17:55:00Z"}},
                        }]},
                    ],
                },
            ],
        }],
    }


class TheRundownAdapterTests(unittest.TestCase):
    def test_normalizes_supported_books_and_main_game_markets(self):
        rows = normalize_events(payload(), retrieved_at=NOW)
        self.assertEqual(len(rows), 5)
        self.assertEqual({row["book"] for row in rows}, {"draftkings", "fanduel", "caesars"})
        self.assertEqual({row["market"] for row in rows}, {"spread", "total"})\n        self.assertFalse(any(row["book"] == "betmgm" for row in rows))
        self.assertTrue(all(row["event_id"] == "event-123" for row in rows))

    def test_preserves_book_timestamp_not_fetch_time(self):
        rows = normalize_events(payload(), retrieved_at=NOW)
        dk = next(row for row in rows if row["book"] == "draftkings")
        self.assertEqual(dk["captured_at"], "2026-12-22T17:55:00Z")
        self.assertEqual(dk["retrieved_at_utc"], "2026-12-22T18:00:00Z")

    def test_preserves_each_total_side(self):
        rows = normalize_events(payload(), retrieved_at=NOW)
        totals = [row for row in rows if row["market"] == "total"]
        self.assertEqual({row["selection"] for row in totals}, {"Over", "Under"})

    def test_ignores_closed_unknown_and_non_main_period_prices(self):
        rows = normalize_events(payload(), retrieved_at=NOW)
        self.assertFalse(any(row["book"] == "betmgm" for row in rows))
        self.assertTrue(any(row["book"] == "caesars" for row in rows))
        self.assertFalse(any(row["provider_affiliate_id"] == "99" for row in rows))
        self.assertEqual(sum(row["market"] == "spread" for row in rows), 3)

    def test_invalid_payload_fails_loudly(self):
        with self.assertRaises(ValueError):
            normalize_events({"games": []}, retrieved_at=NOW)

    def test_eastern_offset_tracks_daylight_saving(self):
        winter = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
        summer = datetime(2026, 7, 1, 18, 0, tzinfo=timezone.utc)
        self.assertEqual(eastern_offset_minutes(winter), 300)
        self.assertEqual(eastern_offset_minutes(summer), 240)


if __name__ == "__main__":
    unittest.main()
