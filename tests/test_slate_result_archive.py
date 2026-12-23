import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from archive_slate_results import completed_results
from evaluate_slate_archive import evaluate_archive


class SlateResultArchiveTests(unittest.TestCase):
    def test_archives_only_final_games_with_numeric_scores(self):
        payload = {
            "date": "2026-12-21",
            "rows": [
                {"date": "2026-12-21", "home_team": "Duke", "away_team": "UNC",
                 "status": "final", "actual_home_points": "80", "actual_away_points": "70"},
                {"date": "2026-12-21", "home_team": "Wake", "away_team": "State",
                 "status": "in_progress", "actual_home_points": 40, "actual_away_points": 35},
                {"date": "2026-12-21", "home_team": "A", "away_team": "B",
                 "status": "final", "actual_home_points": None, "actual_away_points": 60},
            ],
        }
        result = completed_results(payload)
        self.assertEqual(result["completed_games"], 1)
        self.assertEqual(result["games"][0]["actual_home_points"], 80.0)

    def test_evaluator_scores_only_verified_pregame_forecasts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            forecasts, results = root / "forecasts", root / "results"
            forecasts.mkdir()
            results.mkdir()
            (forecasts / "2026-12-21_1100.json").write_text(json.dumps({
                "date": "2026-12-21", "generated_at_utc": "2026-12-21T16:30:00+00:00",
                "games": [
                    {"home_team": "Duke", "away_team": "UNC",
                     "captured_before_tip": True,
                     "projected_home_points": 80, "projected_away_points": 70},
                    {"home_team": "Wake", "away_team": "State",
                     "captured_before_tip": False,
                     "projected_home_points": 70, "projected_away_points": 65},
                ],
            }))
            (results / "2026-12-21.json").write_text(json.dumps({
                "date": "2026-12-21",
                "games": [
                    {"date": "2026-12-21", "home_team": "Duke", "away_team": "UNC",
                     "actual_home_points": 78, "actual_away_points": 72},
                    {"date": "2026-12-21", "home_team": "Wake", "away_team": "State",
                     "actual_home_points": 75, "actual_away_points": 68},
                ],
            }))
            report = evaluate_archive(forecasts, results)
            self.assertEqual(report["matched_forecast_result_pairs"], 2)
            self.assertEqual(report["unique_games_matched"], 2)
            self.assertEqual(report["evaluation"]["games_scored"], 1)
            self.assertEqual(report["evaluation"]["metrics"]["total_mae_points"], 0.0)

    def test_multiple_snapshots_score_latest_verified_pregame_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            forecasts, results = root / "forecasts", root / "results"
            forecasts.mkdir()
            results.mkdir()
            for name, captured, home, away in [
                ("early.json", "2026-12-21T16:30:00+00:00", 80, 70),
                ("late.json", "2026-12-21T17:30:00+00:00", 75, 75),
            ]:
                (forecasts / name).write_text(json.dumps({
                    "date": "2026-12-21", "generated_at_utc": captured,
                    "games": [{"home_team": "Duke", "away_team": "UNC",
                               "captured_before_tip": True,
                               "projected_home_points": home,
                               "projected_away_points": away}],
                }))
            (results / "2026-12-21.json").write_text(json.dumps({
                "date": "2026-12-21",
                "games": [{"date": "2026-12-21", "home_team": "Duke", "away_team": "UNC",
                           "actual_home_points": 75, "actual_away_points": 75}],
            }))
            report = evaluate_archive(forecasts, results)
            self.assertEqual(report["matched_forecast_result_pairs"], 2)
            self.assertEqual(report["unique_games_matched"], 1)
            self.assertEqual(report["evaluation"]["games_scored"], 1)
            self.assertEqual(report["evaluation"]["metrics"]["total_mae_points"], 0.0)

    def test_later_post_tip_snapshot_does_not_replace_verified_pregame(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            forecasts, results = root / "forecasts", root / "results"
            forecasts.mkdir()
            results.mkdir()
            for name, captured, verified, home, away in [
                ("pregame.json", "2026-12-21T16:30:00+00:00", True, 80, 70),
                ("posttip.json", "2026-12-21T19:30:00+00:00", False, 65, 80),
            ]:
                (forecasts / name).write_text(json.dumps({
                    "date": "2026-12-21", "generated_at_utc": captured,
                    "games": [{"home_team": "Duke", "away_team": "UNC",
                               "captured_before_tip": verified,
                               "projected_home_points": home,
                               "projected_away_points": away}],
                }))
            (results / "2026-12-21.json").write_text(json.dumps({
                "date": "2026-12-21",
                "games": [{"date": "2026-12-21", "home_team": "Duke", "away_team": "UNC",
                           "actual_home_points": 80, "actual_away_points": 70}],
            }))
            report = evaluate_archive(forecasts, results)
            self.assertEqual(report["matched_forecast_result_pairs"], 2)
            self.assertEqual(report["unique_games_matched"], 1)
            self.assertEqual(report["unverified_forecast_pairs_excluded"], 1)
            self.assertEqual(report["evaluation"]["games_scored"], 1)
            self.assertEqual(report["evaluation"]["metrics"]["total_mae_points"], 0.0)


if __name__ == "__main__":
    unittest.main()
