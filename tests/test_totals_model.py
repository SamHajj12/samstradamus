import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from totals_model import Team, american_odds_ev, expected_efficiency, simulate_game


HOME = {
    "name": "Home", "adj_off": 110, "adj_def": 98, "tempo": 68,
    "tov_rate": .16, "orb_rate": .29, "three_rate": .38,
    "three_pct": .35, "two_pct": .52, "ftr": .30, "ft_pct": .72,
}
AWAY = {
    "name": "Away", "adj_off": 106, "adj_def": 102, "tempo": 66,
    "tov_rate": .18, "orb_rate": .27, "three_rate": .36,
    "three_pct": .34, "two_pct": .50, "ftr": .28, "ft_pct": .70,
}


class TotalsModelTests(unittest.TestCase):
    def test_expected_efficiency_uses_opponent_defense(self):
        self.assertAlmostEqual(expected_efficiency(Team.from_dict(HOME),
                                                   Team.from_dict(AWAY), 105), 1.13)

    def test_invalid_rate_rejected(self):
        bad = dict(HOME, tov_rate=1.2)
        with self.assertRaises(ValueError):
            Team.from_dict(bad)

    def test_ev_at_even_money_price(self):
        result = american_odds_ev(.55, .45, -110)
        self.assertAlmostEqual(result["break_even_probability"], 110 / 210)
        self.assertGreater(result["ev_per_unit_risked"], 0)

    def test_positive_odds_ev_uses_one_unit_risk_correctly(self):
        result = american_odds_ev(.50, .50, 150)
        self.assertAlmostEqual(result["break_even_probability"], .4)
        self.assertAlmostEqual(result["ev_per_unit_risked"], .25)

    def test_simulation_reproducible_and_has_market_probabilities(self):
        game = {"home": HOME, "away": AWAY,
                "market": {"total": 139.5, "over_odds": -110, "under_odds": -110}}
        first = simulate_game(game, simulations=2000, seed=7, event_samples=2000)
        second = simulate_game(game, simulations=2000, seed=7, event_samples=2000)
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "prototype_unvalidated")
        self.assertAlmostEqual(sum(first["market_comparison"][key]
                                   for key in ("prob_over", "prob_under", "prob_push")), 1.0, places=4)
        self.assertIn("projected_total_mean", first)


if __name__ == "__main__":
    unittest.main()
