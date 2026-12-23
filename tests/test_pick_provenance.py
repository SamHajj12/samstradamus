import unittest

from scripts.build_pick_provenance import build_provenance_report, classify_pick


class PickProvenanceTests(unittest.TestCase):
    def test_legacy_pick_is_unverified(self):
        result = classify_pick({"date": "2026-12-23", "wager": "Example +3"})
        self.assertEqual(result["status"], "legacy_unverified")
        self.assertIn("model_version", result["missing_provenance_fields"])

    def test_complete_pick_is_traceable(self):
        pick = {
            "date": "2026-12-23",
            "sport": "College Basketball",
            "market": "Spread",
            "wager": "Example +3",
            "model_version": "baseline-v1",
            "source_report_id": "report-123",
            "captured_at_utc": "2026-12-23T15:00:00+00:00",
            "market_snapshot_id": "snapshot-456",
            "projection": {"projected_spread_home": 2.1},
        }
        self.assertEqual(classify_pick(pick)["status"], "traceable")

    def test_naive_capture_time_is_not_traceable(self):
        pick = {
            "model_version": "baseline-v1",
            "source_report_id": "report-123",
            "captured_at_utc": "2026-12-23T15:00:00",
            "market_snapshot_id": "snapshot-456",
            "projection": {"projected_total": 145.0},
        }
        result = classify_pick(pick)
        self.assertEqual(result["status"], "legacy_unverified")
        self.assertIn("captured_at_utc_timezone", result["missing_provenance_fields"])

    def test_report_counts_are_consistent(self):
        report = build_provenance_report({"last_updated": "2026-12-23", "bets": [{}, {}]},
                                         generated_at_utc="2026-12-23T15:00:00+00:00")
        self.assertEqual(report["total_picks"], 2)
        self.assertEqual(report["legacy_unverified_picks"], 2)
        self.assertFalse(report["publication_policy"]["new_pipeline_creates_official_picks"])


if __name__ == "__main__":
    unittest.main()
