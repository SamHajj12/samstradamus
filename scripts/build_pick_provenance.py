"""Build a transparent provenance index for published model picks.

Legacy ledger rows are preserved and labeled unverified when they do not
carry the metadata required to reproduce their selection. This script never
creates, edits, ranks, or recommends picks.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED_PROVENANCE = (
    "model_version",
    "source_report_id",
    "captured_at_utc",
    "market_snapshot_id",
    "projection",
)


def classify_pick(pick: dict[str, Any]) -> dict[str, Any]:
    missing = [field for field in REQUIRED_PROVENANCE if pick.get(field) in (None, "")]
    captured = pick.get("captured_at_utc")
    if captured:
        try:
            parsed = datetime.fromisoformat(str(captured).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                missing.append("captured_at_utc_timezone")
        except ValueError:
            missing.append("captured_at_utc_format")
    return {
        "date": pick.get("date"),
        "sport": pick.get("sport"),
        "market": pick.get("market"),
        "wager": pick.get("wager"),
        "status": "traceable" if not missing else "legacy_unverified",
        "model_version": pick.get("model_version"),
        "source_report_id": pick.get("source_report_id"),
        "missing_provenance_fields": missing,
    }


def build_provenance_report(ledger: dict[str, Any], *, generated_at_utc: str | None = None) -> dict[str, Any]:
    picks = ledger.get("bets")
    if not isinstance(picks, list):
        raise ValueError("ledger must contain a bets array")
    classified = [classify_pick(pick) for pick in picks]
    traceable = sum(item["status"] == "traceable" for item in classified)
    return {
        "schema_version": 1,
        "report_type": "published_pick_provenance",
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "ledger_last_updated": ledger.get("last_updated"),
        "total_picks": len(classified),
        "traceable_picks": traceable,
        "legacy_unverified_picks": len(classified) - traceable,
        "picks": classified,
        "publication_policy": {
            "new_pipeline_creates_official_picks": False,
            "required_fields_for_traceability": list(REQUIRED_PROVENANCE),
            "note": "A traceable record has auditable source metadata; this does not by itself certify model quality or a betting edge.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=Path("data/bets.json"))
    parser.add_argument("--output", type=Path, default=Path("data/pick-provenance-latest.json"))
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    report = build_provenance_report(ledger)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("total_picks", "traceable_picks", "legacy_unverified_picks", "output")}, indent=2))


if __name__ == "__main__":
    main()
