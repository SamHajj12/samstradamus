import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from game_projection import project_game


RATINGS = {
    "data_as_of": "2026-12-19",
    "generated_at_utc": "2026-12-21T00:00:00+00:00",
    "method": {"national_average": 105.0,
               "estimated_home_advantage_points_per_100": 4.0},
    "teams": [
        {"team": "Home", "adj_off": 110, "adj_def": 100, "adj_tempo": 70,
         "recent5_off": 120, "recent5_def": 110},
        {"team": "Away", "adj_off": 100, "adj_def": 110, "adj_tempo": 66,
         "recent5_off": 90, "recent5_def": 100},
    ],
}
GAME = {"home_team": "Home", "away_team": "Away", "neutral": False, "home_venue_verified": True}


class ProjectionTests(unittest.TestCase):
    def test_80_20_blend_and_average_tempo(self):
        result = project_game(GAME, RATINGS)
        self.assertEqual(result["projected_pace"], 68.0)
        self.assertEqual(result["season_weight"], .8)
        self.assertEqual(result["recent_weight"], .2)
        self.assertEqual(result["home_advantage_applied_per_100"], 4.0)

    def test_unverified_venue_does_not_apply_home_advantage(self):
        result = project_game(dict(GAME, home_venue_verified=False), RATINGS)
        self.assertEqual(result["home_advantage_applied_per_100"], 0.0)

    def test_neutral_site_removes_home_advantage(self):
        result = project_game(dict(GAME, neutral=True), RATINGS)
        self.assertEqual(result["home_advantage_applied_per_100"], 0.0)

    def test_projection_is_repeatable(self):
        self.assertEqual(project_game(GAME, RATINGS), project_game(GAME, RATINGS))

    def test_missing_team_fails_loudly(self):
        with self.assertRaises(ValueError):
            project_game({"home_team": "Unknown", "away_team": "Away"}, RATINGS)

    def test_invalid_weight_rejected(self):
        with self.assertRaises(ValueError):
            project_game(GAME, RATINGS, season_weight=1.1)


if __name__ == "__main__":
    unittest.main()
