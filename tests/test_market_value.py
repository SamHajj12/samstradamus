import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from market_value import price_value, rank_candidates


def candidate(market, name, prob_win, prob_loss, ev_odds=-110):
    selection = "Home Team" if market == "spread" else "Over"
    line = -3.5 if market == "spread" else 145.5
    return {
        "event_id": "game-1",
        "market": market,
        "name": name,
        "selection": selection,
        "line": line,
        "prob_win": prob_win,
        "prob_loss": prob_loss,
        "quote": {"event_id": "game-1", "market": market, "selection": selection,
                  "book": "draftkings", "line": line, "odds": ev_odds,
                  "captured_at": "2026-12-21T15:00:00Z"},
    }


class MarketValueTests(unittest.TestCase):
    def test_even_money_price(self):
        value = price_value(.55, .45, -110)
        self.assertAlmostEqual(value["break_even_probability"], 110 / 210, places=5)
        self.assertGreater(value["ev_per_unit_risked"], 0)

    def test_push_is_accounted_for(self):
        value = price_value(.5, .4, -110)
        self.assertAlmostEqual(value["push_probability"], .1)

    def test_markets_rank_independently(self):
        result = rank_candidates([
            candidate("spread", "Spread A", .56, .44),
            candidate("spread", "Spread B", .60, .40),
            candidate("total", "Total A", .57, .43),
        ])
        self.assertEqual(result["top_spread"]["name"], "Spread B")
        self.assertEqual(result["top_total"]["name"], "Total A")

    def test_unpriced_candidate_rejected(self):
        item = candidate("total", "unpriced", .6, .4)
        item["quote"] = None
        result = rank_candidates([item])
        self.assertIsNone(result["top_total"])
        self.assertEqual(result["rejected"][0]["reason"], "missing traceable priced quote")

    def test_negative_ev_not_selected(self):
        result = rank_candidates([candidate("spread", "bad", .4, .6)])
        self.assertIsNone(result["top_spread"])

    def test_quote_for_different_event_is_rejected(self):
        item = candidate("spread", "wrong game", .6, .4)
        item["quote"]["event_id"] = "game-2"
        result = rank_candidates([item])
        self.assertIsNone(result["top_spread"])
        self.assertIn("event/market/side/line", result["rejected"][0]["reason"])

    def test_wrong_side_is_rejected(self):
        item = candidate("total", "wrong side", .6, .4)
        item["quote"]["selection"] = "Under"
        result = rank_candidates([item])
        self.assertIsNone(result["top_total"])

    def test_wrong_line_is_rejected(self):
        item = candidate("spread", "wrong line", .6, .4)
        item["quote"]["line"] = -4.5
        result = rank_candidates([item])
        self.assertIsNone(result["top_spread"])

    def test_nonfinite_probabilities_rejected(self):
        with self.assertRaises(ValueError):
            price_value(float("nan"), .4, -110)

    def test_bad_probabilities_rejected(self):
        with self.assertRaises(ValueError):
            price_value(.7, .4, -110)


if __name__ == "__main__":
    unittest.main()
