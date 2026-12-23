from datetime import datetime, timezone

from models.candidate_watchlist import build_projection_watchlist


NOW = datetime(2026, 12, 23, 17, 0, tzinfo=timezone.utc)


def game():
    return {
        "date": "2026-12-23",
        "home_team": "Home",
        "away_team": "Away",
        "projected_spread_home": 5.0,
        "projected_total": 145.5,
        "model_status": "baseline_unvalidated",
    }


def quote(market="spread", line=-3.5, **overrides):
    item = {
        "quote_id": "q1",
        "date": "2026-12-23",
        "home_team": "Home",
        "away_team": "Away",
        "market_type": market,
        "selection": "Home" if market == "spread" else "Over",
        "sportsbook": "ExampleBook",
        "line": line,
        "american_odds": -110,
        "captured_at_utc": "2026-12-23T16:55:00+00:00",
    }
    item.update(overrides)
    return item


def test_spread_gap_is_computed_and_price_is_not_retained():
    report = build_projection_watchlist([game()], [quote()], now=NOW)
    candidate = report["candidates"][0]
    assert candidate["projection_gap_points"] == 1.5
    assert candidate["status"] == "RESEARCH_ONLY_NOT_A_BET"
    assert "american_odds" not in candidate
    assert report["raw_odds_retained"] is False
    assert report["expected_value_calculated"] is False


def test_total_gap_is_computed():
    report = build_projection_watchlist([game()], [quote("total", 141.5)], now=NOW)
    assert report["candidates"][0]["projection_gap_points"] == 4.0


def test_stale_and_unmatched_quotes_are_rejected():
    stale = quote(captured_at_utc="2026-12-23T16:00:00+00:00")
    unmatched = quote(quote_id="q2", home_team="Other")
    report = build_projection_watchlist([game()], [stale, unmatched], now=NOW)
    assert report["accepted_quotes"] == 0
    assert report["rejected_quotes"] == 2


def test_invalid_price_and_duplicate_line_are_rejected():
    bad_price = quote(american_odds=0)
    duplicate = quote(quote_id="q2")
    report = build_projection_watchlist([game()], [bad_price, quote(), duplicate], now=NOW)
    assert report["accepted_quotes"] == 1
    assert report["rejected_quotes"] == 2


def test_naive_now_is_rejected():
    try:
        build_projection_watchlist([game()], [], now=datetime(2026, 12, 23))
    except ValueError as exc:
        assert "timezone" in str(exc)
    else:
        raise AssertionError("naive now should fail")



def test_away_spread_uses_away_side_projection():
    item = quote()
    item["selection"] = "Away"
    item["line"] = 3.5
    report = build_projection_watchlist([game()], [item], now=NOW)
    assert report["candidates"][0]["projection_gap_points"] == -1.5


def test_under_total_gap_direction_is_reversed():
    item = quote("total", 149.5)
    item["selection"] = "Under"
    report = build_projection_watchlist([game()], [item], now=NOW)
    assert report["candidates"][0]["projection_gap_points"] == 4.0


def test_missing_selection_is_rejected():
    item = quote()
    item.pop("selection")
    report = build_projection_watchlist([game()], [item], now=NOW)
    assert report["accepted_quotes"] == 0
    assert "selection" in report["rejected"][0]["reason"]
