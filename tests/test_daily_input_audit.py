from datetime import datetime
from zoneinfo import ZoneInfo

from scripts.audit_daily_inputs import audit_inputs


NOW = datetime(2026, 12, 23, 11, 0, tzinfo=ZoneInfo("America/New_York"))


def game(home="Home", away="Away", **extra):
    return {
        "date": "2026-12-23", "home_team": home, "away_team": away,
        "gender": "men", "division": "D-I", "status": "scheduled",
        "tip_time_et": "2026-12-23T12:00:00-05:00",
        "neutral": False, **extra,
    }


def ratings(names, **extra):
    return {
        "data_as_of": "2026-12-23",
        "teams": [{"team": name} for name in names],
        "source_manifests": {
            "schedule": {"generated_at_utc": "2026-12-23T15:00:00Z"},
            "team_box": {"generated_at_utc": "2026-12-23T15:30:00Z"},
            "team_ids": {"generated_at_utc": "2026-12-23T15:20:00Z"},
        },
        **extra,
    }


def test_clean_inputs_pass_quality_gates():
    report = audit_inputs({"source": "test", "rows": [game()]}, ratings(["Home", "Away"]), now=NOW)
    assert report["overall_status"] == "PASS"
    assert all(gate["status"] == "PASS" for gate in report["gates"].values())


def test_missing_team_rating_blocks_coverage():
    report = audit_inputs({"source": "test", "rows": [game()]}, ratings(["Home"]), now=NOW)
    assert report["gates"]["team_rating_coverage"]["status"] == "BLOCKED"
    assert report["missing_team_ratings"][0]["team"] == "Away"


def test_timezone_free_tip_and_unknown_neutral_flag_are_reported():
    raw = game(tip_time_et="2026-12-23T12:00:00", neutral=None)
    report = audit_inputs({"source": "test", "rows": [raw]}, ratings(["Home", "Away"]), now=NOW)
    assert report["gates"]["pregame_tip_time_integrity"]["status"] == "PARTIAL"
    assert report["gates"]["neutral_site_metadata"]["status"] == "UNKNOWN"


def test_stale_source_manifest_and_ratings_are_flagged():
    report = audit_inputs(
        {"source": "test", "rows": [game()]},
        ratings(["Home", "Away"], data_as_of="2026-12-19",
                source_manifests={"schedule": {"generated_at_utc": "2026-12-22T10:00:00Z"}}),
        now=NOW,
    )
    assert report["gates"]["ratings_freshness"]["status"] == "PARTIAL"
    assert report["gates"]["source_manifest_freshness"]["status"] == "PARTIAL"


def test_conflicting_schedule_rows_are_reported():
    second = game(tip_time_et="2026-12-23T13:00:00-05:00")
    report = audit_inputs(
        {"source": "test", "rows": [game(), second]},
        ratings(["Home", "Away"]), now=NOW,
    )
    assert report["gates"]["schedule_reconciliation"]["status"] == "PARTIAL"
    assert report["schedule_conflicts"]



def test_elapsed_tip_with_scheduled_status_is_not_certified_pregame():
    report = audit_inputs(
        {"source": "test", "rows": [game(tip_time_et="2026-12-23T10:30:00-05:00")]},
        ratings(["Home", "Away"]),
        now=NOW,
    )
    assert report["gates"]["pregame_tip_time_integrity"]["status"] == "PARTIAL"
    assert "already passed" in report["tip_time_issues"][0]["reason"]


def test_missing_required_source_manifest_is_unknown():
    partial = ratings(["Home", "Away"])
    partial["source_manifests"].pop("team_ids")
    report = audit_inputs({"source": "test", "rows": [game()]}, partial, now=NOW)
    assert report["gates"]["source_manifest_freshness"]["status"] == "PARTIAL"
    assert any(item["source"] == "team_ids" and item["status"] == "UNKNOWN"
               for item in report["source_manifests"])
