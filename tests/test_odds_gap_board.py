import sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from inspect_odds_gap_board import inspect_board, inspect_widget

class OddsGapBoardTests(unittest.TestCase):
    def test_counts_ncaab_and_keeps_only_schema_metadata(self):
        payload={"as_of":"2026-12-22T11:00:00-05:00",
          "live_url":"https://theoddsgap.com/college-basketball-odds",
          "attribution":"The Odds Gap","license":"Quote with attribution",
          "games":[
            {"sport":"NCAAB","home":"Home U","away":"Away U",
             "best_home":{"odds":"-110","label":"DraftKings"},
             "best_away":{"odds":"+100","label":"FanDuel"}},
            {"sport":"NBA","home":"Home","away":"Away","moneyline":-120}]}
        result=inspect_board(payload)
        self.assertEqual(result["ncaab_games_count"],1)
        self.assertEqual(result["games_count"],2)
        self.assertFalse(result["raw_odds_retained"])
        self.assertEqual(result["sample_nested_field_names"]["best_home"],["label","odds"])
        self.assertNotIn("-110",str(result))
        self.assertNotIn("+100",str(result))
    def test_spread_widget_metadata_only(self):
        payload={"sport":"NCAAB","market":"spread","count":2,"last_updated":"2026-12-22T16:00:00Z",
          "games":[
            {"sport":"NCAAB","home":"Home","away":"Away",
             "home_spread":-3.5,"away_spread":3.5,
             "home_best":{"odds":"-110","label":"DraftKings"},
             "away_best":{"odds":"-110","label":"FanDuel"}}
          ],
          "available_books":[{"key":"draftkings","label":"DraftKings"}]}
        result=inspect_widget(payload,"spread")
        self.assertEqual(result["games_count"],1)
        self.assertEqual(result["last_updated"],"2026-12-22T16:00:00Z")
        self.assertIn("home_spread",result["sample_game_field_names"])
        self.assertNotIn("-110",str(result))
        self.assertNotIn("3.5",str(result))
    def test_total_widget_metadata_only(self):
        result=inspect_widget({"games":[{"sport":"NCAAB","total":145.5,"over_best":{"odds":"-110"}}],
          "last_updated":"2026-12-22T16:00:00Z"},"total")
        self.assertIn("total",result["sample_game_field_names"])
        self.assertNotIn("145.5",str(result))
    def test_rejects_unknown_shape(self):
        with self.assertRaises(ValueError): inspect_board({"as_of":"2026-12-22","events":[]})
        with self.assertRaises(ValueError): inspect_widget({"events":[]},"spread")
    def test_recognizes_full_league_label(self):
        result=inspect_board({"games":[{"league":"Men's College Basketball","home":"A","away":"B"}]})
        self.assertEqual(result["ncaab_games_count"],1)

if __name__=="__main__": unittest.main()
