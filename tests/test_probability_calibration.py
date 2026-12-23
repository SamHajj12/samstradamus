from datetime import datetime, timedelta, timezone
import random

from models.probability_calibration import assess_probability_calibration


def record(i, probability=0.5, outcome=0):
    stamp = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=i)
    return {
        "event_id": f"game-{i}",
        "market": "total",
        "selection": "Over",
        "captured_at_utc": stamp.isoformat(),
        "probability": probability,
        "outcome": outcome,
    }


def test_insufficient_history_blocks_calibration():
    report = assess_probability_calibration([record(i) for i in range(20)])
    assert report["status"] == "BLOCKED_INSUFFICIENT_HISTORICAL_DATA"
    assert report["calibration_released"] is False
    assert report["official_picks_created"] is False


def test_duplicate_market_records_are_rejected():
    first = record(1, 0.6, 1)
    duplicate = dict(first)
    report = assess_probability_calibration([first, duplicate])
    assert report["records_accepted"] == 1
    assert report["records_rejected"] == 1


def test_invalid_probability_and_timezone_are_rejected():
    bad_probability = record(1, 1.2, 1)
    bad_time = record(2, 0.4, 0)
    bad_time["captured_at_utc"] = "2024-01-01T12:00:00"
    report = assess_probability_calibration([bad_probability, bad_time])
    assert report["records_accepted"] == 0
    assert report["records_rejected"] == 2


def test_single_class_holdout_blocks_calibration():
    rows = []
    for i in range(400):
        rows.append(record(i, 0.5, 0 if i < 280 else 1))
    report = assess_probability_calibration(rows)
    assert report["status"] == "BLOCKED_SINGLE_CLASS_SAMPLE"


def test_sufficient_history_produces_holdout_metrics_without_forcing_pass():
    rng = random.Random(44)
    rows = []
    for i in range(600):
        p = 0.2 + 0.6 * rng.random()
        # Outcomes are generated from the supplied probability for this test;
        # this checks the chronological evaluation path, not production quality.
        y = int(rng.random() < p)
        rows.append(record(i, p, y))
    report = assess_probability_calibration(rows)
    assert report["training_rows"] >= 200
    assert report["holdout_rows"] >= 100
    assert "raw_holdout" in report["metrics"]
    assert "calibrated_holdout" in report["metrics"]
    if report["status"] != "PASS":
        assert report["calibration_released"] is False
        assert report["calibration"] is None
