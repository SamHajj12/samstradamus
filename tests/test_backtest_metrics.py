import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from backtest_metrics import evaluate_predictions


class BacktestMetricsTests(unittest.TestCase):
    def test_score_and_probability_metrics(self):
        rows = [{
            "captured_before_tip": True,
            "predicted_home_points": 80, "predicted_away_points": 70,
            "actual_home_points": 78, "actual_away_points": 72,
            "home_win_probability": .7,
        }]
        result = evaluate_predictions(rows)
        self.assertEqual(result["games_scored"], 1)
        self.assertEqual(result["metrics"]["total_mae_points"], 0)
        self.assertEqual(result["metrics"]["spread_margin_mae_points"], 4)
        self.assertAlmostEqual(result["metrics"]["home_win_brier_score"], .09)

    def test_rejects_postgame_or_incomplete_rows(self):
        rows = [
            {"captured_before_tip": False},
            {"captured_before_tip": True, "predicted_home_points": 70},
        ]
        result = evaluate_predictions(rows)
        self.assertEqual(result["games_scored"], 0)
        self.assertEqual(len(result["excluded"]), 2)
        self.assertIsNone(result["metrics"])

    def test_no_win_prob_is_not_fabricated(self):
        row = {"captured_before_tip": True,
               "predicted_home_points": 70, "predicted_away_points": 65,
               "actual_home_points": 71, "actual_away_points": 64}
        result = evaluate_predictions([row])
        self.assertIsNone(result["metrics"]["home_win_brier_score"])

    def test_invalid_probability_does_not_break_score_metrics(self):
        row = {"captured_before_tip": True,
               "predicted_home_points": 70, "predicted_away_points": 65,
               "actual_home_points": 71, "actual_away_points": 64,
               "home_win_probability": "not-a-number"}
        result = evaluate_predictions([row])
        self.assertEqual(result["games_scored"], 1)
        self.assertEqual(result["metrics"]["games_with_win_probabilities"], 0)
        self.assertEqual(result["excluded"][0]["reason"], "non-numeric home win probability")

    def test_pregame_flag_must_be_boolean_true(self):
        row = {"captured_before_tip": "false",
               "predicted_home_points": 70, "predicted_away_points": 65,
               "actual_home_points": 71, "actual_away_points": 64}
        result = evaluate_predictions([row])
        self.assertEqual(result["games_scored"], 0)


if __name__ == "__main__":
    unittest.main()
