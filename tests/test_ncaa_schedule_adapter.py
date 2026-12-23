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

    def test_espn_scheduled_status_overrides_zero_score_placeholders(self):
        self.assertEqual(fetch_ncaa_schedule._status("STATUS_SCHEDULED", "0", "0"), "scheduled")
        self.assertEqual(fetch_ncaa_schedule._status("STATUS_FINAL", "78", "72"), "final")

    def test_completed_schedule_rows_preserve_final_scores(self):
        rows = build_today_rows(self.schedule, self.teams, "2026-12-21")
        final = rows[1]
        self.assertEqual(final["status"], "final")
        self.assertEqual(final["actual_home_points"], 80.0)
        self.assertEqual(final["actual_away_points"], 70.0)
        self.assertIsNone(rows[0]["actual_home_points"])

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
        original_espn = fetch_ncaa_schedule.fetch_espn_today
        original_alias = fetch_ncaa_schedule.fetch_release_parquet
        try:
            fetch_ncaa_schedule.fetch_release_parquet = lambda url: pd.DataFrame()
            fetch_ncaa_schedule.fetch_parquet = lambda path: (
                self.teams if path.startswith("team_ids/") else self.schedule
            )
            fetch_ncaa_schedule.fetch_espn_today = lambda teams, today, aliases=None: ([], {"espn_events_returned": 0, "espn_d1_games_matched": 0})
            result = fetch_ncaa_schedule.collect_today(2027, "2026-12-21")
            self.assertEqual(result["source_rows_for_date"], 3)
            self.assertIn("schedule_columns", result)
            self.assertIn("unmatched_team_values", result)
            self.assertEqual(result["schedule_total_rows"], 4)
            self.assertEqual(result["schedule_date_min"], "2026-12-20")
            self.assertEqual(result["schedule_date_max"], "2026-12-21")
            self.assertTrue(result["requested_date_in_range"])
            self.assertEqual(result["coverage_status"], "archive_rows_only")
        finally:
            fetch_ncaa_schedule.fetch_parquet = original
            fetch_ncaa_schedule.fetch_espn_today = original_espn
            fetch_ncaa_schedule.fetch_release_parquet = original_alias

    def test_month_day_year_dates_are_normalized_for_filtering(self):
        schedule = self.schedule.copy()
        schedule["game_date"] = schedule["game_date"].map(lambda value: pd.to_datetime(value).strftime("%m/%d/%Y"))
        rows = build_today_rows(schedule, self.teams, "2026-12-21")
        self.assertEqual(len(rows), 2)

    def test_requested_date_outside_feed_range_is_explained(self):
        original = fetch_ncaa_schedule.fetch_parquet
        original_espn = fetch_ncaa_schedule.fetch_espn_today
        original_alias = fetch_ncaa_schedule.fetch_release_parquet
        try:
            fetch_ncaa_schedule.fetch_release_parquet = lambda url: pd.DataFrame()
            fetch_ncaa_schedule.fetch_parquet = lambda path: (
                self.teams if path.startswith("team_ids/") else self.schedule
            )
            fetch_ncaa_schedule.fetch_espn_today = lambda teams, today: ([], {"espn_events_returned": 0, "espn_d1_games_matched": 0})
            result = fetch_ncaa_schedule.collect_today(2027, "2026-12-22")
            self.assertEqual(result["source_rows_for_date"], 0)
            self.assertFalse(result["requested_date_in_range"])
            self.assertEqual(result["coverage_status"], "requested_date_outside_schedule_range")
        finally:
            fetch_ncaa_schedule.fetch_parquet = original
            fetch_ncaa_schedule.fetch_espn_today = original_espn
            fetch_ncaa_schedule.fetch_release_parquet = original_alias

    def test_required_schema_is_enforced(self):
        with self.assertRaises(ValueError):
            build_today_rows(pd.DataFrame([{"home": "Duke"}]), self.teams, "2026-12-21")




    def test_fetch_espn_today_passes_alias_crosswalk_to_bridge(self):
        original_get = fetch_ncaa_schedule.requests.get
        original_bridge = fetch_ncaa_schedule.build_espn_ncaa_bridge
        original_parse = fetch_ncaa_schedule.parse_espn_scoreboard
        seen = {}
        class Response:
            def raise_for_status(self):
                pass
            def json(self):
                return {"events": []}
        try:
            fetch_ncaa_schedule.requests.get = lambda *args, **kwargs: Response()
            def bridge(teams, aliases, season):
                seen["aliases"] = aliases
                seen["season"] = season
                return {}
            fetch_ncaa_schedule.build_espn_ncaa_bridge = bridge
            fetch_ncaa_schedule.parse_espn_scoreboard = lambda payload, teams, today, bridge: []
            aliases = pd.DataFrame([{"season": "2026-27", "ncaa_team_id": "1", "espn_team_id": "150"}])
            rows, diagnostics = fetch_ncaa_schedule.fetch_espn_today(
                self.teams, "2026-12-22", aliases
            )
            self.assertEqual(rows, [])
            self.assertIs(seen["aliases"], aliases)
            self.assertEqual(seen["season"], 2027)
        finally:
            fetch_ncaa_schedule.requests.get = original_get
            fetch_ncaa_schedule.build_espn_ncaa_bridge = original_bridge
            fetch_ncaa_schedule.parse_espn_scoreboard = original_parse

    def test_espn_ids_bridge_to_season_ncaa_team_ids(self):
        crosswalk = pd.DataFrame([
            {"season": "2026-27", "ncaa_team_id": "1", "espn_team_id": 150},
            {"season": "2026-27", "ncaa_team_id": "2", "espn_team_id": 153},
            {"season": "2025-26", "ncaa_team_id": "1", "espn_team_id": 999},
            {"season": "2026-27", "ncaa_team_id": "999", "espn_team_id": 999},
        ])
        bridge = fetch_ncaa_schedule.build_espn_ncaa_bridge(self.teams, crosswalk, 2027)
        self.assertEqual(bridge, {"150": "1", "153": "2"})
        payload = {"events": [{
            "id": "bridge-game", "date": "2026-12-21T18:00:00Z",
            "competitions": [{"competitors": [
                {"homeAway": "home", "team": {"id": "150", "displayName": "Duke Blue Devils"}},
                {"homeAway": "away", "team": {"id": "153", "displayName": "North Carolina Tar Heels"}}
            ]}]
        }]}
        rows = fetch_ncaa_schedule.parse_espn_scoreboard(payload, self.teams, "2026-12-21", bridge)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["home_team"], "Duke")
        self.assertEqual(rows[0]["away_team"], "North Carolina")
        self.assertEqual(rows[0]["home_display_name"], "Duke Blue Devils")
        self.assertEqual(rows[0]["away_display_name"], "North Carolina Tar Heels")

    def test_espn_scoreboard_parser_filters_to_d1_and_maps_status(self):
        payload = {"events": [{
            "id": "123", "date": "2026-12-21T23:00:00Z",
            "competitions": [{
                "neutralSite": True,
                "venue": {"fullName": "Neutral Arena"},
                "competitors": [
                    {"homeAway": "home", "team": {"id": "1", "displayName": "Duke"}, "score": "35"},
                    {"homeAway": "away", "team": {"id": "2", "displayName": "North Carolina"}, "score": "31"}
                ],
                "status": {"type": {"name": "STATUS_IN_PROGRESS", "description": "In Progress"}}
            }]
        }, {
            "id": "124", "date": "2026-12-21T20:00:00Z",
            "competitions": [{"competitors": [
                {"homeAway": "home", "team": {"id": "999", "displayName": "Non-DI"}},
                {"homeAway": "away", "team": {"id": "2", "displayName": "North Carolina"}}
            ]}]
        }]}
        rows = fetch_ncaa_schedule.parse_espn_scoreboard(payload, self.teams, "2026-12-21")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event_id"], "espn:123")
        self.assertEqual(rows[0]["status"], "in_progress")
        self.assertTrue(rows[0]["neutral_verified"])
        self.assertTrue(rows[0]["home_venue_verified"])

    def test_espn_date_filter_uses_eastern_calendar_date(self):
        payload = {"events": [{
            "id": "late", "date": "2026-12-22T02:00:00Z",
            "competitions": [{"competitors": [
                {"homeAway": "home", "team": {"id": "1", "displayName": "Duke"}},
                {"homeAway": "away", "team": {"id": "2", "displayName": "North Carolina"}}
            ]}]
        }]}
        rows = fetch_ncaa_schedule.parse_espn_scoreboard(payload, self.teams, "2026-12-21")
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
