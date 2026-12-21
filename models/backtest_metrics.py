"""Evaluate archived pregame predictions against completed game results.

This module refuses to infer historical pregame inputs. It scores only records
that contain predictions captured before tip and verified final outcomes.
"""
from __future__ import annotations

import math
from typing import Any


def evaluate_predictions(rows: list[dict[str, Any]]) -> dict[str, Any]:
    usable = []
    excluded = []
    for index, row in enumerate(rows):
        if row.get("captured_before_tip") is not True:
            excluded.append({"index": index, "reason": "prediction not verified pregame"})
            continue
        required = ("predicted_home_points", "predicted_away_points",
                    "actual_home_points", "actual_away_points")
        missing = [key for key in required if row.get(key) is None]
        if missing:
            excluded.append({"index": index, "reason": f"missing fields: {', '.join(missing)}"})
            continue
        try:
            values = {key: float(row[key]) for key in required}
        except (TypeError, ValueError):
            excluded.append({"index": index, "reason": "non-numeric score"})
            continue
        if not all(math.isfinite(value) for value in values.values()):
            excluded.append({"index": index, "reason": "non-finite score"})
            continue
        usable.append({**row, **values, "_source_index": index})

    if not usable:
        return {
            "games_scored": 0,
            "excluded": excluded,
            "metrics": None,
            "warning": "No verified pregame predictions with final scores; no model performance claim is possible.",
        }

    total_errors = []
    spread_errors = []
    brier = []
    log_losses = []
    for row in usable:
        predicted_total = row["predicted_home_points"] + row["predicted_away_points"]
        actual_total = row["actual_home_points"] + row["actual_away_points"]
        predicted_margin = row["predicted_home_points"] - row["predicted_away_points"]
        actual_margin = row["actual_home_points"] - row["actual_away_points"]
        total_errors.append(abs(predicted_total - actual_total))
        spread_errors.append(abs(predicted_margin - actual_margin))
        if row.get("home_win_probability") is not None and actual_margin != 0:
            try:
                probability = float(row["home_win_probability"])
            except (TypeError, ValueError):
                excluded.append({"index": row["_source_index"], "reason": "non-numeric home win probability"})
                continue
            if not math.isfinite(probability) or not 0 <= probability <= 1:
                excluded.append({"index": row["_source_index"], "reason": "invalid home win probability"})
                continue
            outcome = 1.0 if actual_margin > 0 else 0.0
            brier.append((probability - outcome) ** 2)
            clipped = min(1 - 1e-12, max(1e-12, probability))
            log_losses.append(-(outcome * math.log(clipped) + (1 - outcome) * math.log(1 - clipped)))

    metrics = {
        "total_mae_points": round(sum(total_errors) / len(total_errors), 4),
        "spread_margin_mae_points": round(sum(spread_errors) / len(spread_errors), 4),
        "home_win_brier_score": round(sum(brier) / len(brier), 6) if brier else None,
        "home_win_log_loss": round(sum(log_losses) / len(log_losses), 6) if log_losses else None,
        "games_with_win_probabilities": len(brier),
    }
    return {
        "games_scored": len(usable),
        "excluded": excluded,
        "metrics": metrics,
        "warning": "Metrics are descriptive only; use chronological out-of-sample periods and compare against market baselines.",
    }
