import sys
import unittest
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_ncaa_schedule import build_today_rows


class NcaaScheduleAdapterTests(unittest.TestCase):
    def setUp(self):
        self.teams = pd.DataFrame([
            {"id": "1", "team": "Duke"},
            {"id": "2", "team": "North Carolina"},
        ])
        self.schedule = pd.DataFrame([
            {"game_date": "2026-12-21", "home": "Duke", "away": "North Carolina",
             "home_score": None, "away_score": None, "contest_id": "g1"},
            {"game_date": "2026-12-21", "home": "Duke", "away": "Non-DI",
             "home_score": None, "away_score": None, "contest_id": "g2"},
            {"game_date": "2026-12-20", "home": "Duke", "away": "North Carolina",
             "home_score": 80, "away_score": 70, "contest_id": "g3"},
            {"game_date": "2026-12-21", "home": "Duke", "away": "North Carolina",
             "home_score": 80, "away_score": 70, "contest_id": "g4"},
        ])

    def test_filters_to_today_and_crosswalk_teams(self):
        rows = build_today_rows(self.schedule, self.teams, "2026-12-21")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["status"], "scheduled")
        self.assertEqual(rows[1]["status"], "final")

    def test_unknown_venue_and_neutral_are_not_assumed(self):
        row = build_today_rows(self.schedule, self.teams, "2026-12-21")[0]
        self.assertFalse(row["home_venue_verified"])
        self.assertFalse(row["neutral_verified"])
        self.assertIsNone(row["venue"])

    def test_required_schema_is_enforced(self):
        with self.assertRaises(ValueError):
            build_today_rows(pd.DataFrame([{"home": "Duke"}]), self.teams, "2026-12-21")


if __name__ == "__main__":
    unittest.main()
