#!/usr/bin/env python3
"""Validate public NCAAB widget quote freshness and exact schedule matching.

Prices are normalized and checked in memory only. The output contains counts,
source timestamps, and errors, never raw odds or market lines.
"""
from __future__ import annotations
import argparse, json, os
from datetime import datetime, timezone
from pathlib import Path
import requests
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"models"))
from odds_gap_adapter import normalize_widget_quotes

WIDGET_URL="https://theoddsgap.com/api/widget-data"
USER_AGENT="Samstradamus/1.0 (personal model research)"

def fetch_widget(market):
    response=requests.get(
        WIDGET_URL,
        params={"sport":"NCAAB","market":market,"limit":10},
        headers={"User-Agent":USER_AGENT,"Accept":"application/json"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only-et-window",action="store_true")
    args=parser.parse_args()
    if args.only_et_window:
        from zoneinfo import ZoneInfo
        hour=datetime.now(ZoneInfo("America/New_York")).hour
        if hour not in (11,12):
            print(json.dumps({"skipped":True,"reason":"outside 11:30 AM / 12:30 PM ET windows","current_et_hour":hour}))
            return 0
    schedule_path=ROOT/"data/todays-schedule.json"
    if not schedule_path.exists():
        raise RuntimeError("Current NCAA schedule file is missing")
    schedule=json.loads(schedule_path.read_text(encoding="utf-8"))
    rows=schedule.get("rows")
    if not isinstance(rows,list):
        raise RuntimeError("Current NCAA schedule has no rows array")
    now=datetime.now(timezone.utc)
    results={}
    for market in ("spread","total"):
        try:
            payload=fetch_widget(market)
            report=normalize_widget_quotes(payload,market,rows,now=now,max_age_minutes=20)
            # Deliberately discard the in-memory quote objects before output.
            report.pop("quotes",None)
            results[market]=report
        except Exception as exc:
            results[market]={"market":market,"error":f"{type(exc).__name__}: {exc}"}
    summary={
        "source":"The Odds Gap public NCAAB widgets",
        "checked_at_utc":now.isoformat(),
        "schedule_games":len(rows),
        "markets":results,
        "raw_odds_retained":False,
        "picks_created":False,
    }
    print(json.dumps(summary,indent=2,sort_keys=True))
    lines=[
        "## Samstradamus public market quote validation","",
        f"- NCAA schedule games: {len(rows)}",
        "- Raw odds retained or printed: No",
        "- Picks created: No",
        "",
        "| Market | Widget games | Schedule matches | Fresh quote sides | Source age (min) |",
        "|---|---:|---:|---:|---:|",
    ]
    for market in ("spread","total"):
        item=results[market]
        lines.append(
            f"| {market} | {item.get('widget_games','error')} | "
            f"{item.get('schedule_games_matched','-')} | "
            f"{item.get('fresh_quote_sides','-')} | "
            f"{item.get('source_age_minutes','-')} |"
        )
        if item.get("error"):
            lines.append(f"- {market} error: {item['error']}")
    lines += ["","Freshness threshold: 20 minutes. Matching requires both teams and tip time within 15 minutes. No quote is selected unless the exact event, market, side, and line match."]
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as handle:
            handle.write("\n".join(lines)+"\n")
    return 0 if all("error" not in results[m] for m in results) else 1

if __name__=="__main__": raise SystemExit(main())
