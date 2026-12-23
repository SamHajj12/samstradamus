from scripts.build_shadow_candidate_report import build_shadow_report


def test_shadow_report_records_observations_but_never_creates_picks():
    pipeline = {
        "date": "2026-12-23",
        "generated_at_utc": "2026-12-23T16:00:00+00:00",
        "report_type": "integrated_daily_pipeline_diagnostic",
        "gates": {
            "schedule_reconciled": {"status": "PASS", "detail": "ok"},
            "ratings_validated": {"status": "PASS", "detail": "ok"},
            "projections_completed": {"status": "PASS", "detail": "ok"},
        },
    }
    watchlist = {
        "coverage_status": "PARTIAL_WIDGET_LIMIT_10",
        "source": "The Odds Gap public NCAAB widgets",
        "market_coverage": {"spread": {"source_updated_at": "2026-12-23T15:59:00Z"}},
        "candidates": [{
            "home_team": "Home",
            "away_team": "Away",
            "market_type": "spread",
            "selection": "Home",
            "projection_gap_points": 4.5,
            "absolute_projection_gap_points": 4.5,
        }],
    }

    report = build_shadow_report(pipeline, watchlist)

    assert report["observation_count"] == 1
    assert report["candidate_observations"][0]["evaluation_status"] == "SHADOW_ONLY_NOT_ACTIONABLE"
    assert report["candidate_observations"][0]["official_pick"] is False
    assert report["market_coverage_status"] == "PARTIAL_WIDGET_LIMIT_10"
    assert report["probabilities_calibrated"] is False
    assert report["expected_value_calculated"] is False
    assert report["official_picks_created"] is False
    assert report["ledger_written"] is False
    assert "probabilities_calibrated" in {b["gate"] for b in report["release_blockers"]}


def test_missing_watchlist_produces_empty_shadow_report():
    report = build_shadow_report(
        {"date": "2026-12-23", "gates": {}},
        None,
    )
    assert report["candidate_observations"] == []
    assert report["market_coverage_status"] == "UNAVAILABLE"
    assert report["official_picks_created"] is False
