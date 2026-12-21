import sys
import unittest
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_ncaa_schedule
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

    def test_team_ids_and_live_status_are_supported(self):
        schedule = pd.DataFrame([{
            "game_date": "2026-12-21", "home": "1", "away": "2",
            "home_score": 31, "away_score": 28, "status": "in progress",
            "contest_id": "g5"
        }])
        row = build_today_rows(schedule, self.teams, "2026-12-21")[0]
        self.assertEqual(row["status"], "in_progress")

    def test_collect_today_reports_source_rows_without_scope_error(self):
        original = fetch_ncaa_schedule.fetch_parquet
        try:
            fetch_ncaa_schedule.fetch_parquet = lambda path: (
                self.teams if path.startswith("team_ids/") else self.schedule
            )
            result = fetch_ncaa_schedule.collect_today(2027, "2026-12-21")
            self.assertEqual(result["source_rows_for_date"], 3)
            self.assertIn("schedule_columns", result)
            self.assertIn("unmatched_team_values", result)
            self.assertEqual(result["schedule_total_rows"], 4)
            self.assertEqual(result["schedule_date_min"], "2026-12-20")
            self.assertEqual(result["schedule_date_max"], "2026-12-21")
            self.assertTrue(result["requested_date_in_range"])
            self.assertEqual(result["coverage_status"], "source_rows_present")
        finally:
            fetch_ncaa_schedule.fetch_parquet = original

    def test_month_day_year_dates_are_normalized_for_filtering(self):
        schedule = self.schedule.copy()
        schedule["game_date"] = schedule["game_date"].map(lambda value: pd.to_datetime(value).strftime("%m/%d/%Y"))
        rows = build_today_rows(schedule, self.teams, "2026-12-21")
        self.assertEqual(len(rows), 2)

    def test_requested_date_outside_feed_range_is_explained(self):
        original = fetch_ncaa_schedule.fetch_parquet
        try:
            fetch_ncaa_schedule.fetch_parquet = lambda path: (
                self.teams if path.startswith("team_ids/") else self.schedule
            )
            result = fetch_ncaa_schedule.collect_today(2027, "2026-12-22")
            self.assertEqual(result["source_rows_for_date"], 0)
            self.assertFalse(result["requested_date_in_range"])
            self.assertEqual(result["coverage_status"], "requested_date_outside_schedule_range")
        finally:
            fetch_ncaa_schedule.fetch_parquet = original

    def test_required_schema_is_enforced(self):
        with self.assertRaises(ValueError):
            build_today_rows(pd.DataFrame([{"home": "Duke"}]), self.teams, "2026-12-21")


if __name__ == "__main__":
    unittest.main()
