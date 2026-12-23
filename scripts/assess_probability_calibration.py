"""Assess chronological probability calibration from a verified pregame archive."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from models.probability_calibration import assess_probability_calibration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/probability-history.json"))
    parser.add_argument("--output", type=Path, default=Path("data/probability-calibration-report.json"))
    parser.add_argument("--minimum-train", type=int, default=200)
    parser.add_argument("--minimum-holdout", type=int, default=100)
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("input JSON must contain a records array")
    report = assess_probability_calibration(
        records, minimum_train=args.minimum_train,
        minimum_holdout=args.minimum_holdout,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "records_accepted": report["records_accepted"],
        "training_rows": report["training_rows"],
        "holdout_rows": report["holdout_rows"],
        "calibration_released": report["calibration_released"],
        "output": str(args.output),
    }, indent=2))


if __name__ == "__main__":
    main()
