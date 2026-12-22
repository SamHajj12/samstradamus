import sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from inspect_odds_gap_board import inspect_board
class OddsGapBoardTests(unittest.TestCase):
    def test_counts_ncaab_and_keeps_only_schema_metadata(self):
        payload={"as_of":"2026-12-22T11:00:00-05:00",
          "live_url":"https://theoddsgap.com/college-basketball-odds",
          "attribution":"The Odds Gap","license":"Quote with attribution",
          "games":[
            {"sport":"NCAAB","home":"Home U","away":"Away U",
             "spread_data":{"line":-4.5,"odds":-110},
             "totals_data":{"line":145.5,"over":-110,"under":-110}},
            {"sport":"NBA","home":"Home","away":"Away","moneyline":-120}]}
        result=inspect_board(payload)
        self.assertEqual(result["ncaab_games_count"],1)
        self.assertEqual(result["games_count"],2)
        self.assertFalse(result["raw_odds_retained"])
        self.assertIn("spread_data",result["ncaab_market_field_names"])
        self.assertNotIn("-110",str(result))
        self.assertNotIn("145.5",str(result))
    def test_rejects_unknown_shape(self):
        with self.assertRaises(ValueError):
            inspect_board({"as_of":"2026-12-22T11:00:00-05:00","events":[]})
    def test_recognizes_full_league_label(self):
        result=inspect_board({"games":[{"league":"Men's College Basketball","home":"A","away":"B"}]})
        self.assertEqual(result["ncaab_games_count"],1)
if __name__=="__main__": unittest.main()
