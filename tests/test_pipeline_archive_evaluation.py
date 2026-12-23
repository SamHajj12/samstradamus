import json

from scripts.evaluate_pipeline_archive import evaluate_pipeline_archive


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_evaluates_latest_verified_pregame_pipeline_snapshot(tmp_path):
    forecasts = tmp_path / "pipeline-history"
    results = tmp_path / "slate-results"
    write_json(results / "2026-12-23.json", {
        "date": "2026-12-23",
        "games": [{
            "date": "2026-12-23",
            "home_team": "Home",
            "away_team": "Away",
            "actual_home_points": 80,
            "actual_away_points": 70,
        }],
    })
    base = {
        "date": "2026-12-23",
        "report_type": "integrated_daily_pipeline_diagnostic",
        "games": [{
            "home_team": "Home",
            "away_team": "Away",
            "projected_home_points": 75,
            "projected_away_points": 72,
            "captured_before_tip": True,
            "captured_at_utc": "2026-12-23T15:00:00+00:00",
            "tip_time_et": "2026-12-23T16:00:00-05:00",
            "ratings_data_as_of": "2026-12-23",
        }],
    }
    earlier = {**base, "generated_at_utc": "2026-12-23T14:00:00+00:00"}
    earlier["games"] = [{**base["games"][0], "projected_home_points": 70,
                         "captured_at_utc": "2026-12-23T14:00:00+00:00"}]
    later = {**base, "generated_at_utc": "2026-12-23T15:00:00+00:00"}
    later["games"] = [{**base["games"][0],
                       "captured_at_utc": "2026-12-23T15:00:00+00:00"}]
    write_json(forecasts / "earlier.json", earlier)
    write_json(forecasts / "later.json", later)

    report = evaluate_pipeline_archive(forecasts, results)

    assert report["unique_verified_pregame_games_scored"] == 1
    assert report["evaluation"]["games_scored"] == 1
    assert report["evaluation"]["metrics"]["total_mae_points"] == 3.0
    assert report["evaluation"]["metrics"]["spread_margin_mae_points"] == 7.0


def test_excludes_missing_tip_and_post_tip_snapshots(tmp_path):
    forecasts = tmp_path / "pipeline-history"
    results = tmp_path / "slate-results"
    write_json(results / "2026-12-23.json", {
        "date": "2026-12-23",
        "games": [
            {"date": "2026-12-23", "home_team": "Home A", "away_team": "Away A",
             "actual_home_points": 80, "actual_away_points": 70},
            {"date": "2026-12-23", "home_team": "Home B", "away_team": "Away B",
             "actual_home_points": 75, "actual_away_points": 68},
        ],
    })
    write_json(forecasts / "report.json", {
        "date": "2026-12-23",
        "generated_at_utc": "2026-12-23T15:00:00+00:00",
        "games": [
            {"home_team": "Home A", "away_team": "Away A",
             "projected_home_points": 78, "projected_away_points": 69,
             "captured_before_tip": None},
            {"home_team": "Home B", "away_team": "Away B",
             "projected_home_points": 74, "projected_away_points": 67,
             "captured_before_tip": False},
        ],
    })

    report = evaluate_pipeline_archive(forecasts, results)

    assert report["unique_verified_pregame_games_scored"] == 0
    assert report["unverified_or_post_tip_pairs_excluded"] == 2
    assert report["evaluation"]["metrics"] is None


def test_conflicting_final_scores_are_not_scored(tmp_path):
    forecasts = tmp_path / "pipeline-history"
    results = tmp_path / "slate-results"
    for name, home_score in (("first.json", 80), ("second.json", 81)):
        write_json(results / name, {
            "date": "2026-12-23",
            "games": [{
                "date": "2026-12-23", "home_team": "Home", "away_team": "Away",
                "actual_home_points": home_score, "actual_away_points": 70,
            }],
        })
    write_json(forecasts / "report.json", {
        "date": "2026-12-23",
        "generated_at_utc": "2026-12-23T15:00:00+00:00",
        "games": [{
            "home_team": "Home", "away_team": "Away",
            "projected_home_points": 79, "projected_away_points": 71,
            "captured_before_tip": True,
        }],
    })

    report = evaluate_pipeline_archive(forecasts, results)

    assert report["conflicting_result_games_excluded"] == 1
    assert report["unique_verified_pregame_games_scored"] == 0



def test_boolean_claim_without_timezone_aware_capture_and_tip_is_rejected(tmp_path):
    forecasts = tmp_path / "pipeline-history"
    results = tmp_path / "slate-results"
    write_json(results / "2026-12-23.json", {
        "date": "2026-12-23",
        "games": [{
            "date": "2026-12-23", "home_team": "Home", "away_team": "Away",
            "actual_home_points": 80, "actual_away_points": 70,
        }],
    })
    write_json(forecasts / "report.json", {
        "date": "2026-12-23",
        "generated_at_utc": "2026-12-23T15:00:00+00:00",
        "games": [{
            "home_team": "Home", "away_team": "Away",
            "projected_home_points": 79, "projected_away_points": 71,
            "captured_before_tip": True,
            "captured_at_utc": "2026-12-23T15:00:00",
            "tip_time_et": "2026-12-23T16:00:00-05:00",
        }],
    })

    report = evaluate_pipeline_archive(forecasts, results)

    assert report["unique_verified_pregame_games_scored"] == 0
    assert report["unverified_or_post_tip_pairs_excluded"] == 1


def test_capture_timestamp_must_precede_tip_even_when_boolean_claims_true(tmp_path):
    forecasts = tmp_path / "pipeline-history"
    results = tmp_path / "slate-results"
    write_json(results / "2026-12-23.json", {
        "date": "2026-12-23",
        "games": [{
            "date": "2026-12-23", "home_team": "Home", "away_team": "Away",
            "actual_home_points": 80, "actual_away_points": 70,
        }],
    })
    write_json(forecasts / "report.json", {
        "date": "2026-12-23",
        "generated_at_utc": "2026-12-23T15:00:00+00:00",
        "games": [{
            "home_team": "Home", "away_team": "Away",
            "projected_home_points": 79, "projected_away_points": 71,
            "captured_before_tip": True,
            "captured_at_utc": "2026-12-23T21:00:00+00:00",
            "tip_time_et": "2026-12-23T16:00:00-05:00",
        }],
    })

    report = evaluate_pipeline_archive(forecasts, results)

    assert report["unique_verified_pregame_games_scored"] == 0
    assert report["unverified_or_post_tip_pairs_excluded"] == 1
