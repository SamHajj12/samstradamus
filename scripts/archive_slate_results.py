"""Archive completed NCAA results for later forecast evaluation."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


def completed_results(schedule_payload: dict[str, Any]) -> dict[str, Any]:
    rows = []
    for game in schedule_payload.get("rows", []):
        if str(game.get("status", "")).casefold() != "final":
            continue
        try:
            home = float(game["actual_home_points"])
            away = float(game["actual_away_points"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(home) and math.isfinite(away)):
            continue
        rows.append({
            "date": str(game.get("date", schedule_payload.get("date", "")))[:10],
            "home_team": str(game["home_team"]).strip(),
            "away_team": str(game["away_team"]).strip(),
            "actual_home_points": home,
            "actual_away_points": away,
            "event_id": game.get("event_id"),
            "schedule_source": game.get("schedule_source"),
        })
    return {
        "schema_version": 1,
        "date": schedule_payload.get("date"),
        "source": schedule_payload.get("source"),
        "completed_games": len(rows),
        "games": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schedule_json", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/slate-results"))
    args = parser.parse_args()
    payload = json.loads(args.schedule_json.read_text(encoding="utf-8"))
    result = completed_results(payload)
    if not result.get("date"):
        raise ValueError("schedule payload is missing its date")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / f"{result['date']}.json"
    output.write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({"date": result["date"], "completed_games": result["completed_games"],
                      "output": str(output)}, indent=2))


if __name__ == "__main__":
    main()
