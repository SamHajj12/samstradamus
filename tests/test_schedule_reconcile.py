import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from schedule_reconcile import canonical_team, normalize_game, reconcile_schedules


NOW = datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc)


def game(home="Duke", away="Texas Tech", **kwargs):
    row = {"date": "2026-12-21", "home_team": home, "away_team": away,
           "gender": "men", "division": "D-I", "status": "scheduled",
           "tip_time_et": "19:00", "venue": "Cameron Indoor"}
    row.update(kwargs)
    return row


class ScheduleReconcileTests(unittest.TestCase):
    def test_duplicate_sources_merge(self):
        result = reconcile_schedules({"A": [game()], "B": [game()]}, now=NOW)
        self.assertEqual(len(result["eligible_games"]), 1)
        self.assertEqual(result["eligible_games"][0]["source_count"], 2)

    def test_canceled_excluded(self):
        result = reconcile_schedules({"A": [game(status="canceled")]}, now=NOW)
        self.assertEqual(result["eligible_games"], [])
        self.assertIn("canceled", result["excluded"][0]["reason"])

    def test_final_excluded(self):
        result = reconcile_schedules({"A": [game(status="final")]}, now=NOW)
        self.assertEqual(result["eligible_games"], [])

    def test_womens_game_rejected(self):
        result = reconcile_schedules({"A": [game(gender="women")]}, now=NOW)
        self.assertEqual(result["eligible_games"], [])
        self.assertTrue(result["excluded"])

    def test_non_d1_rejected(self):
        result = reconcile_schedules({"A": [game(division="D-II")]}, now=NOW)
        self.assertEqual(result["eligible_games"], [])

    def test_conflicting_venue_is_flagged(self):
        result = reconcile_schedules(
            {"A": [game()], "B": [game(venue="Neutral Arena", neutral=True)]}, now=NOW)
        self.assertTrue(result["eligible_games"][0]["schedule_conflict"])
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertIsNone(result["eligible_games"][0]["venue"])

    def test_alias_normalization(self):
        self.assertEqual(canonical_team("UConn"), "connecticut")

    def test_unknown_status_rejected(self):
        with self.assertRaises(ValueError):
            normalize_game(game(status="maybe"), "source")


if __name__ == "__main__":
    unittest.main()
