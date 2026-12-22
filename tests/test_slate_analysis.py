import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from run_slate_analysis import analyze_slate


RATINGS = {
    "data_as_of": "2026-12-19",
    "method": {"national_average": 105.0,
               "estimated_home_advantage_points_per_100": 4.0},
    "teams": [
        {"team": "Home", "adj_off": 110, "adj_def": 100, "adj_tempo": 70,
         "recent5_off": 120, "recent5_def": 110},
        {"team": "Away", "adj_off": 100, "adj_def": 110, "adj_tempo": 66,
         "recent5_off": 90, "recent5_def": 100},
    ],
}
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=ZoneInfo("America/New_York"))
ROW = {"date": "2026-12-21", "home_team": "Home", "away_team": "Away",
       "gender": "men", "division": "D-I", "status": "scheduled"}


class SlateAnalysisTests(unittest.TestCase):
    def test_full_slate_projection_counts(self):
        report = analyze_slate({"A": [ROW], "B": [ROW]}, RATINGS, now=NOW)
        self.assertEqual(report["eligible_games"], 1)
        self.assertEqual(report["projected_games"], 1)
        self.assertEqual(report["schedule_observations"], 2)
        self.assertEqual(len(report["games"]), 1)
        self.assertEqual(report["generated_at_utc"], "2026-12-21T17:00:00+00:00")

    def test_future_tip_is_verified_pregame(self):
        row = dict(ROW, tip_time_et="2026-12-21T18:00:00Z")
        report = analyze_slate({"A": [row]}, RATINGS, now=NOW)
        self.assertIs(report["games"][0]["captured_before_tip"], True)
        self.assertEqual(report["games"][0]["capture_status"], "verified_pregame")

    def test_missing_tip_time_is_not_assumed_pregame(self):
        report = analyze_slate({"A": [ROW]}, RATINGS, now=NOW)
        self.assertIsNone(report["games"][0]["captured_before_tip"])
        self.assertEqual(report["games"][0]["capture_status"], "tip_time_missing")

    def test_in_progress_game_is_never_verified_pregame(self):
        row = dict(ROW, status="in_progress", tip_time_et="2026-12-21T18:00:00Z")
        report = analyze_slate({"A": [row]}, RATINGS, now=NOW)
        self.assertIs(report["games"][0]["captured_before_tip"], False)
        self.assertEqual(report["games"][0]["capture_status"], "already_in_progress")

    def test_missing_rating_team_reported_not_silently_dropped(self):
        row = dict(ROW, away_team="Missing Team")
        report = analyze_slate({"A": [row]}, RATINGS, now=NOW)
        self.assertEqual(report["eligible_games"], 1)
        self.assertEqual(report["projected_games"], 0)
        self.assertEqual(len(report["unprojected_games"]), 1)

    def test_stale_ratings_are_flagged(self):
        old = dict(RATINGS, data_as_of="2026-12-10")
        report = analyze_slate({"A": [ROW]}, old, now=NOW)
        self.assertEqual(report["ratings_age_days"], 11)
        self.assertIn("stale-input", report["ratings_freshness_warning"])

    def test_missing_ratings_date_is_not_assumed_fresh(self):
        missing = dict(RATINGS)
        missing.pop("data_as_of")
        report = analyze_slate({"A": [ROW]}, missing, now=NOW)
        self.assertIsNone(report["ratings_age_days"])
        self.assertIn("cannot be verified", report["ratings_freshness_warning"])

    def test_model_and_coverage_warnings_present(self):
        report = analyze_slate({"A": [ROW]}, RATINGS, now=NOW)
        self.assertIn("not calibrated", report["model_warning"])
        self.assertIn("does not prove", report["coverage_warning"])


if __name__ == "__main__":
    unittest.main()
