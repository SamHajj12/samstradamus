from datetime import datetime
from zoneinfo import ZoneInfo

from scripts.run_daily_pipeline import build_pipeline_report


NOW = datetime(2026, 12, 23, 11, 0, tzinfo=ZoneInfo("America/New_York"))


def row(home, away):
    return {
        "date": "2026-12-23",
        "home_team": home,
        "away_team": away,
        "gender": "men",
        "division": "D-I",
        "status": "scheduled",
        "tip_time_et": None,
    }


def ratings(teams):
    return {
        "data_as_of": "2026-12-23",
        "method": {"national_average": 100, "estimated_home_advantage_points_per_100": 2.5},
        "teams": [
            {
                "team": name,
                "adj_off": 110,
                "adj_def": 95,
                "recent5_off": 108,
                "recent5_def": 97,
                "adj_tempo": 68,
            }
            for name in teams
        ],
    }


def test_projects_all_games_in_batches_of_at_most_ten():
    games = [row(f"Home {i}", f"Away {i}") for i in range(11)]
    team_names = [name for i in range(11) for name in (f"Home {i}", f"Away {i}")]
    report = build_pipeline_report(
        {"source": "test_feed", "coverage_status": "current_scoreboard_rows_present", "rows": games},
        ratings(team_names),
        now=NOW,
    )
    assert report["eligible_games"] == 11
    assert report["projected_games"] == 11
    assert [batch["games"] for batch in report["batches"]] == [10, 1]
    assert report["gates"]["projections_completed"]["status"] == "PASS"


def test_missing_team_rating_is_reported_not_dropped():
    report = build_pipeline_report(
        {"source": "test_feed", "coverage_status": "archive_rows_only",
         "rows": [row("Home", "Away")]},
        ratings(["Home"]),
        now=NOW,
    )
    assert report["eligible_games"] == 1
    assert report["projected_games"] == 0
    assert report["unprojected_games"][0]["home_team"] == "Home"
    assert report["gates"]["projections_completed"]["status"] == "BLOCKED"


def test_market_and_publication_gates_stay_blocked_without_integrations():
    report = build_pipeline_report(
        {"source": "test_feed", "coverage_status": "current_scoreboard_rows_present",
         "rows": [row("Home", "Away")]},
        ratings(["Home", "Away"]),
        now=NOW,
    )
    assert report["gates"]["spread_quotes_matched"]["status"] == "BLOCKED"
    assert report["gates"]["total_quotes_matched"]["status"] == "BLOCKED"
    assert report["gates"]["probabilities_calibrated"]["status"] == "BLOCKED"
    assert report["gates"]["candidates_ranked"]["status"] == "BLOCKED"
    assert report["gates"]["publication_verified"]["status"] == "BLOCKED"
    assert report["official_picks_created"] is False


def test_batch_size_above_ten_is_rejected():
    try:
        build_pipeline_report({"rows": []}, {}, now=NOW, batch_size=11)
    except ValueError as exc:
        assert "between 1 and 10" in str(exc)
    else:
        raise AssertionError("batch_size above ten should fail")



def test_capture_time_is_verified_against_tip_and_live_status():
    games = [
        {**row("Home Early", "Away Early"), "tip_time_et": "2026-12-23T12:00:00-05:00"},
        {**row("Home Late", "Away Late"), "tip_time_et": "2026-12-23T10:00:00-05:00"},
        {**row("Home Unknown", "Away Unknown"), "tip_time_et": None},
        {**row("Home Live", "Away Live"), "status": "in_progress",
         "tip_time_et": "2026-12-23T12:00:00-05:00"},
    ]
    team_names = [name for game in games for name in (game["home_team"], game["away_team"])]
    report = build_pipeline_report(
        {"source": "test_feed", "coverage_status": "current_scoreboard_rows_present",
         "rows": games},
        ratings(team_names),
        now=NOW,
    )
    by_home = {game["home_team"]: game for game in report["games"]}
    assert by_home["Home Early"]["captured_before_tip"] is True
    assert by_home["Home Early"]["capture_status"] == "verified_pregame"
    assert by_home["Home Late"]["captured_before_tip"] is False
    assert by_home["Home Late"]["capture_status"] == "at_or_after_tip"
    assert by_home["Home Unknown"]["captured_before_tip"] is None
    assert by_home["Home Unknown"]["capture_status"] == "tip_time_missing"
    assert by_home["Home Live"]["captured_before_tip"] is False
    assert by_home["Home Live"]["capture_status"] == "already_in_progress"

def test_input_quality_is_embedded_without_suppressing_research_projections():
    report = build_pipeline_report(
        {"source": "test_feed", "coverage_status": "current_scoreboard_rows_present",
         "rows": [row("Home", "Away")]},
        ratings(["Home", "Away"]),
        now=NOW,
    )
    assert report["input_quality"]["report_type"] == "daily_input_quality_audit"
    assert report["input_quality"]["overall_status"] == "PARTIAL"
    assert report["gates"]["input_quality"]["status"] == "PARTIAL"
    # Missing source-manifest provenance is visible, but point projections
    # remain available as research diagnostics rather than being hidden.
    assert report["projected_games"] == 1
    assert report["gates"]["projections_completed"]["status"] == "PASS"
    assert "Research-only" in report["projection_scope"]
    assert report["official_picks_created"] is False

