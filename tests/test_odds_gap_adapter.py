import sys, unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"models"))
from odds_gap_adapter import match_event, normalize_widget_quotes, choose_exact_widget_quote, _book_key

NOW=datetime(2026,12,22,20,10,tzinfo=timezone.utc)
SCHEDULE=[{
    "event_id":"espn:123","home_team":"Boston University",
    "away_team":"Maine","tip_time_et":"2026-12-22T20:00:00Z",
    "status":"scheduled"
}]

class OddsGapAdapterTests(unittest.TestCase):
    def payload(self, updated="2026-12-22T20:05:00Z"):
        return {"sport":"NCAAB","last_updated":updated,"games":[{
            "home":"Boston University","away":"Maine",
            "commence_time":"2026-12-22T20:00:00Z",
            "home_best":{"label":"DraftKings","line":-4.5,"odds":-110},
            "away_best":{"label":"FanDuel","line":4.5,"odds":-108}
        }]}

    def test_matches_both_teams_and_tip_time(self):
        result=match_event(self.payload()["games"][0],SCHEDULE)
        self.assertEqual(result["event_id"],"espn:123")

    def test_matches_espn_display_names_when_canonical_names_differ(self):
        widget={"home":"Long Beach St 49ers","away":"Portland Pilots",
                "commence_time":"2026-12-22T22:00:00Z"}
        schedule=[{
            "event_id":"espn:456","home_team":"Long Beach State",
            "away_team":"Portland","home_display_name":"Long Beach State Beach",
            "away_display_name":"Portland Pilots",
            "tip_time_et":"2026-12-22T22:00:00Z","status":"scheduled"
        }]
        self.assertEqual(match_event(widget,schedule)["event_id"],"espn:456")

    def test_mascot_suffix_and_state_abbreviation_are_supported(self):
        widget={"home":"Michigan St Spartans","away":"Oakland Golden Grizzlies",
                "commence_time":"2026-12-22T23:00:00Z"}
        schedule=[{
            "event_id":"espn:789","home_team":"Michigan St.",
            "away_team":"Oakland","tip_time_et":"2026-12-22T23:00:00Z",
            "status":"scheduled"
        }]
        self.assertEqual(match_event(widget,schedule)["event_id"],"espn:789")

    def test_explicit_little_rock_and_fort_wayne_widget_aliases(self):
        schedule = [
            {
                "event_id": "espn:little-rock",
                "home_team": "Memphis",
                "away_team": "Little Rock",
                "tip_time_et": "2026-12-23T01:00:00Z",
                "status": "scheduled",
            },
            {
                "event_id": "espn:fort-wayne",
                "home_team": "Wisconsin",
                "away_team": "Purdue Fort Wayne",
                "tip_time_et": "2026-12-23T01:00:00Z",
                "status": "scheduled",
            },
        ]
        little_rock = {
            "home": "Memphis Tigers",
            "away": "Arkansas-Little Rock Trojans",
            "commence_time": "2026-12-23T01:00:00Z",
        }
        fort_wayne = {
            "home": "Wisconsin Badgers",
            "away": "Fort Wayne Mastodons",
            "commence_time": "2026-12-23T01:00:00Z",
        }
        self.assertEqual(match_event(little_rock, schedule)["event_id"], "espn:little-rock")
        self.assertEqual(match_event(fort_wayne, schedule)["event_id"], "espn:fort-wayne")

    def test_rejects_ambiguous_schedule_match(self):
        duplicate=dict(SCHEDULE[0])
        duplicate["event_id"]="espn:other"
        self.assertIsNone(match_event(self.payload()["games"][0],SCHEDULE+[duplicate]))

    def test_normalizes_both_spread_sides_in_memory(self):
        report=normalize_widget_quotes(self.payload(), "spread", SCHEDULE, now=NOW)
        self.assertEqual(report["schedule_games_matched"],1)
        self.assertEqual(report["normalized_quote_sides"],2)
        self.assertEqual(report["fresh_quote_sides"],2)
        self.assertEqual(report["unmatched_matchups"],[])
        self.assertEqual(report["nearby_schedule_candidates"],[])
        self.assertEqual(report["quotes"][0]["event_id"],"espn:123")
        self.assertEqual(report["quotes"][0]["selection"],"Boston University")
        self.assertEqual(report["quotes"][0]["book"],"draftkings")

    def test_stale_source_quotes_are_not_eligible(self):
        report=normalize_widget_quotes(self.payload("2026-12-22T19:30:00Z"),
                                       "spread",SCHEDULE,now=NOW)
        self.assertTrue(report["stale"])
        self.assertEqual(report["fresh_quote_sides"],0)
        self.assertEqual(report["unmatched_matchups"],[])
        self.assertIsNone(choose_exact_widget_quote(
            report,"spread","espn:123","Boston University",-4.5,now=NOW))

    def test_fresh_exact_quote_can_be_selected(self):
        report=normalize_widget_quotes(self.payload(),"spread",SCHEDULE,now=NOW)
        quote=choose_exact_widget_quote(
            report,"spread","espn:123","Boston University",-4.5,now=NOW)
        self.assertEqual(quote["book"],"draftkings")
        self.assertEqual(quote["odds"],-110)

    def test_total_over_under_are_separate_sides(self):
        payload={"last_updated":"2026-12-22T20:05:00Z","games":[{
            "home":"Boston University","away":"Maine",
            "commence_time":"2026-12-22T20:00:00Z",
            "line":145.5,
            "over_best":{"label":"DraftKings","line":145.5,"odds":-110},
            "under_best":{"label":"FanDuel","line":145.5,"odds":-105}
        }]}
        report=normalize_widget_quotes(payload,"total",SCHEDULE,now=NOW)
        self.assertEqual(report["normalized_quote_sides"],2)
        self.assertEqual({q["selection"] for q in report["quotes"]},{"Over","Under"})

    def test_sportsbook_display_name_variants(self):
        self.assertEqual(_book_key("DraftKings Sportsbook"),"draftkings")
        self.assertEqual(_book_key("FanDuel Sportsbook"),"fanduel")
        self.assertEqual(_book_key("BetMGM"),"betmgm")
        self.assertEqual(_book_key("Caesars Sportsbook"),"caesars")
        self.assertEqual(_book_key("Pinnacle"),"other")

    def test_rejects_timezone_free_timestamp(self):
        with self.assertRaises(ValueError):
            normalize_widget_quotes(self.payload("2026-12-22T20:05:00"),
                                    "spread",SCHEDULE,now=NOW)

if __name__=="__main__": unittest.main()
