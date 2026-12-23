"""Chronological, out-of-sample probability calibration gate.

This module assesses probability records produced by a separate model. It
never creates probabilities from point projections. Calibration is released
only when there are enough dated observations and the fitted mapping improves
holdout Brier score, log loss, and expected calibration error.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("captured_at_utc is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("captured_at_utc must include timezone")
    return parsed.astimezone(timezone.utc)


def _logit(probability: float) -> float:
    p = min(1 - 1e-9, max(1e-9, probability))
    return math.log(p / (1 - p))


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-min(value, 700))
        return 1 / (1 + z)
    z = math.exp(max(value, -700))
    return z / (1 + z)


def _fit_platt(rows: list[tuple[float, int]]) -> tuple[float, float]:
    """Fit logistic calibration on logit(raw probability), using GD + L2."""
    xs = [_logit(p) for p, _ in rows]
    ys = [y for _, y in rows]
    intercept, slope = 0.0, 1.0
    rate, regularization = 0.03, 1e-3
    for _ in range(6000):
        grad_i = grad_s = 0.0
        for x, y in zip(xs, ys):
            error = _sigmoid(intercept + slope * x) - y
            grad_i += error
            grad_s += error * x
        grad_i = grad_i / len(rows)
        grad_s = grad_s / len(rows) + regularization * slope
        intercept -= rate * grad_i
        slope -= rate * grad_s
        if abs(grad_i) + abs(grad_s) < 1e-8:
            break
    return intercept, slope


def _metrics(probabilities: list[float], outcomes: list[int], bins: int = 10) -> dict[str, float]:
    n = len(outcomes)
    brier = sum((p - y) ** 2 for p, y in zip(probabilities, outcomes)) / n
    log_loss = -sum(
        y * math.log(max(1e-12, min(1 - 1e-12, p)))
        + (1 - y) * math.log(max(1e-12, min(1 - 1e-12, 1 - p)))
        for p, y in zip(probabilities, outcomes)
    ) / n
    ece = 0.0
    for bucket in range(bins):
        members = [(p, y) for p, y in zip(probabilities, outcomes)
                   if min(bins - 1, int(p * bins)) == bucket]
        if members:
            confidence = sum(p for p, _ in members) / len(members)
            observed = sum(y for _, y in members) / len(members)
            ece += len(members) / n * abs(confidence - observed)
    return {
        "brier_score": round(brier, 6),
        "log_loss": round(log_loss, 6),
        "expected_calibration_error_10_bins": round(ece, 6),
    }


def assess_probability_calibration(
    records: list[dict[str, Any]],
    *,
    minimum_train: int = 200,
    minimum_holdout: int = 100,
    holdout_fraction: float = 0.30,
) -> dict[str, Any]:
    """Evaluate chronological calibration and release coefficients only on pass.

    Required record fields: event_id, market, selection, captured_at_utc,
    probability, outcome. Outcomes are binary 0/1 and probabilities are model
    probabilities recorded before the event. Duplicate event/market/selection
    records are rejected rather than counted twice.
    """
    if minimum_train < 2 or minimum_holdout < 2:
        raise ValueError("minimum sample sizes must be at least 2")
    if not 0.1 <= holdout_fraction <= 0.5:
        raise ValueError("holdout_fraction must be between 0.1 and 0.5")

    accepted: list[tuple[datetime, float, int]] = []
    rejected: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for index, row in enumerate(records):
        label = str(row.get("event_id") or f"row_{index + 1}")
        try:
            required = ("event_id", "market", "selection", "captured_at_utc",
                        "probability", "outcome")
            missing = [key for key in required if row.get(key) in (None, "")]
            if missing:
                raise ValueError("missing fields: " + ", ".join(missing))
            key = (str(row["event_id"]), str(row["market"]).lower(),
                   str(row["selection"]).casefold())
            if key in seen:
                raise ValueError("duplicate event/market/selection")
            probability = float(row["probability"])
            if not math.isfinite(probability) or not 0 < probability < 1:
                raise ValueError("probability must be finite and strictly between 0 and 1")
            if isinstance(row["outcome"], bool):
                outcome = int(row["outcome"])
            elif row["outcome"] in (0, 1):
                outcome = int(row["outcome"])
            else:
                raise ValueError("outcome must be binary 0 or 1")
            stamp = _timestamp(row["captured_at_utc"])
            seen.add(key)
            accepted.append((stamp, probability, outcome))
        except (TypeError, ValueError) as exc:
            rejected.append({"record_id": label, "reason": str(exc)})

    accepted.sort(key=lambda item: item[0])
    n = len(accepted)
    split = int(n * (1 - holdout_fraction))
    train, holdout = accepted[:split], accepted[split:]
    base = {
        "schema_version": 1,
        "report_type": "chronological_probability_calibration",
        "records_accepted": n,
        "records_rejected": len(rejected),
        "rejected": rejected,
        "training_rows": len(train),
        "holdout_rows": len(holdout),
        "holdout_fraction": holdout_fraction,
        "calibration_released": False,
        "official_picks_created": False,
    }
    if len(train) < minimum_train or len(holdout) < minimum_holdout:
        return {
            **base,
            "status": "BLOCKED_INSUFFICIENT_HISTORICAL_DATA",
            "minimum_train": minimum_train,
            "minimum_holdout": minimum_holdout,
            "metrics": None,
            "warning": "No calibrated probabilities are released until chronological training and holdout sample minimums are met.",
        }

    train_pairs = [(p, y) for _, p, y in train]
    holdout_raw = [p for _, p, _ in holdout]
    holdout_y = [y for _, _, y in holdout]
    if len({y for _, y in train_pairs}) < 2 or len(set(holdout_y)) < 2:
        return {
            **base,
            "status": "BLOCKED_SINGLE_CLASS_SAMPLE",
            "metrics": None,
            "warning": "Both outcomes must occur in training and holdout periods.",
        }

    intercept, slope = _fit_platt(train_pairs)
    calibrated = [_sigmoid(intercept + slope * _logit(p)) for p in holdout_raw]
    raw_metrics = _metrics(holdout_raw, holdout_y)
    calibrated_metrics = _metrics(calibrated, holdout_y)
    passed = all(
        calibrated_metrics[key] <= raw_metrics[key] + 1e-9
        for key in ("brier_score", "log_loss", "expected_calibration_error_10_bins")
    )
    return {
        **base,
        "status": "PASS" if passed else "BLOCKED_CALIBRATION_NOT_IMPROVED",
        "calibration_released": passed,
        "metrics": {
            "raw_holdout": raw_metrics,
            "calibrated_holdout": calibrated_metrics,
        },
        "calibration": {"method": "Platt scaling on logit(probability)",
                        "intercept": round(intercept, 8),
                        "slope": round(slope, 8)} if passed else None,
        "warning": (
            "Holdout-only metrics; repeat across rolling seasons and market segments before production use."
            if passed else
            "Calibration did not improve every required holdout metric; raw probabilities remain unapproved."
        ),
    }
