"""Normalize and reconcile men's D-I basketball schedule observations.

Collectors must provide explicit source metadata. The reconciler never guesses
gender/division or silently resolves conflicting tip times and venues.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo
import re
from typing import Any


def canonical_team(name: str) -> str:
    value = re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()
    aliases = {
        "uconn": "connecticut",
        "miami fl": "miami florida",
        "miami oh": "miami ohio",
        "ole miss": "mississippi",
        "nc state": "north carolina state",
        "saint marys": "saint marys california",
    }
    return aliases.get(value, value)


def normalize_game(raw: dict[str, Any], source: str) -> dict[str, Any]:
    required = ("date", "home_team", "away_team", "gender", "division", "status")
    missing = [key for key in required if raw.get(key) in (None, "")]
    if missing:
        raise ValueError(f"schedule row missing: {', '.join(missing)}")
    gender = str(raw["gender"]).strip().lower()
    division = str(raw["division"]).strip().upper()
    if gender not in {"men", "mens", "m"}:
        raise ValueError("not a men's schedule row")
    if division not in {"D-I", "DI", "DIVISION I"}:
        raise ValueError("not a Division I schedule row")
    date = str(raw["date"])[:10]
    datetime.strptime(date, "%Y-%m-%d")
    home, away = str(raw["home_team"]).strip(), str(raw["away_team"]).strip()
    if canonical_team(home) == canonical_team(away):
        raise ValueError("home and away teams must differ")
    status = str(raw["status"]).strip().lower()
    if status not in {"scheduled", "in_progress", "final", "canceled", "postponed"}:
        raise ValueError(f"unknown game status: {status}")
    return {
        **raw,
        "date": date,
        "home_team": home,
        "away_team": away,
        "home_key": canonical_team(home),
        "away_key": canonical_team(away),
        "gender": "men",
        "division": "D-I",
        "status": status,
        "source": source,
        "venue": str(raw.get("venue") or "").strip() or None,
        "tip_time_et": str(raw.get("tip_time_et") or "").strip() or None,
        "neutral": bool(raw.get("neutral", False)),
    }


def reconcile_schedules(
    source_rows: dict[str, list[dict[str, Any]]],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Merge independent source rows and return eligible games plus audit counts."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must include a timezone")
    today = current.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    observations: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    excluded: list[dict[str, str]] = []
    source_counts = {}
    for source, rows in source_rows.items():
        source_counts[source] = len(rows)
        for raw in rows:
            try:
                game = normalize_game(raw, source)
            except (ValueError, TypeError) as exc:
                excluded.append({"source": source, "reason": str(exc)})
                continue
            key = (game["date"], game["home_key"], game["away_key"])
            observations.setdefault(key, []).append(game)

    eligible = []
    conflicts = []
    for key, games in sorted(observations.items()):
        dates = games[0]["date"]
        if dates != today:
            excluded.append({"source": ",".join(g["source"] for g in games),
                             "reason": f"not today's game date: {dates}"})
            continue
        statuses = {g["status"] for g in games}
        if "canceled" in statuses:
            excluded.append({"source": ",".join(g["source"] for g in games),
                             "reason": "canceled by at least one source"})
            continue
        if statuses == {"final"}:
            excluded.append({"source": ",".join(g["source"] for g in games),
                             "reason": "already final"})
            continue
        # Keep games with uncertain status, but make the uncertainty explicit.
        status = "in_progress" if "in_progress" in statuses else "scheduled"
        times = sorted({g["tip_time_et"] for g in games if g["tip_time_et"]})
        venues = sorted({g["venue"] for g in games if g["venue"]})
        if len(times) > 1 or len(venues) > 1:
            conflicts.append({
                "game": f"{games[0]['away_team']} at {games[0]['home_team']}",
                "tip_times_et": times,
                "venues": venues,
                "sources": [g["source"] for g in games],
            })
        preferred = games[0]
        eligible.append({
            "date": dates,
            "home_team": preferred["home_team"],
            "away_team": preferred["away_team"],
            "home_key": preferred["home_key"],
            "away_key": preferred["away_key"],
            "status": status,
            "tip_time_et": times[0] if len(times) == 1 else None,
            "venue": venues[0] if len(venues) == 1 else None,
            "neutral": any(g["neutral"] for g in games),
            "sources": sorted({g["source"] for g in games}),
            "source_count": len(games),
            "schedule_conflict": len(times) > 1 or len(venues) > 1,
        })
    return {
        "date": today,
        "source_counts": source_counts,
        "observations": sum(source_counts.values()),
        "unique_games": len(observations),
        "eligible_games": eligible,
        "excluded": excluded,
        "conflicts": conflicts,
        "coverage_warning": (
            "Only supplied source rows were reconciled; this result does not prove "
            "complete national schedule coverage."
        ),
    }
