import sys, unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from backtest_ratings_snapshots import select_pregame_snapshot, _metric_block

class WalkForwardSnapshotTests(unittest.TestCase):
    def snap(self, generated, as_of, sha):
        return {"sha":sha,"generated_at":datetime.fromisoformat(generated),
                "ratings":{"data_as_of":as_of}}
    def test_only_prior_date_snapshot_is_eligible(self):
        rows=[
          self.snap("2026-12-20T22:00:00+00:00","2026-12-21","same-day-data"),
          self.snap("2026-12-20T18:00:00+00:00","2026-12-19","prior-day"),
          self.snap("2026-12-21T16:00:00+00:00","2026-12-20","future-generated")
        ]
        chosen=select_pregame_snapshot(rows,"2026-12-21")
        self.assertEqual(chosen["sha"],"prior-day")
    def test_same_day_snapshot_is_allowed_only_before_tip(self):
        rows=[
          self.snap("2026-12-21T16:00:00+00:00","2026-12-21","before-tip"),
          self.snap("2026-12-21T22:00:00+00:00","2026-12-21","after-tip"),
          self.snap("2026-12-21T15:00:00+00:00","2026-12-22","future-data")
        ]
        chosen=select_pregame_snapshot(rows,"2026-12-21",game_start="2026-12-21T19:00:00-05:00")
        self.assertEqual(chosen["sha"],"before-tip")
    def test_selects_latest_valid_prior_snapshot(self):
        rows=[
          self.snap("2026-12-18T17:00:00+00:00","2026-12-17","old"),
          self.snap("2026-12-19T17:00:00+00:00","2026-12-18","new")
        ]
        self.assertEqual(select_pregame_snapshot(rows,"2026-12-20")["sha"],"new")
    def test_metrics_are_projection_only(self):
        rows=[
          {"predicted_total":150,"actual_total":146,"predicted_margin":8,"actual_margin":10},
          {"predicted_total":140,"actual_total":144,"predicted_margin":-2,"actual_margin":-4}
        ]
        result=_metric_block(rows)
        self.assertEqual(result["games"],2)
        self.assertEqual(result["total_mae_points"],4.0)
        self.assertEqual(result["spread_margin_mae_points"],2.0)
        self.assertNotIn("roi",result)
    def test_no_rows_returns_none(self):
        self.assertIsNone(_metric_block([]))

if __name__=="__main__": unittest.main()
