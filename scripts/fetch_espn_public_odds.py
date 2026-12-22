#!/usr/bin/env python3
"""Collect public ESPN NCAAB lines without API key, account, or subscription."""
from __future__ import annotations
import argparse, json, sys, time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import requests
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"models"))
from espn_public_odds import CORE, normalize_odds_collection

def fetch_event(event_id,home,away,*,session=requests):
    url=f"{CORE}/events/{event_id}/competitions/{event_id}/odds"
    try:
        response=session.get(url,params={"limit":100},
             headers={"User-Agent":"Samstradamus/1.0 public college basketball research"},timeout=25)
        response.raise_for_status()
        return normalize_odds_collection(response.json(),event_id=event_id,home_team=home,
            away_team=away,retrieved_at=datetime.now(timezone.utc),session=session),None
    except Exception as exc:
        return [],f"{type(exc).__name__}: {exc}"

def collect(schedule,*,session=requests,pause_seconds=0.15):
    rows=[]; errors=[]; requested=0
    for game in schedule.get("rows") or []:
        event=str(game.get("event_id") or "")
        if event.startswith("espn:"): event=event.split(":",1)[1]
        if not event.isdigit() or str(game.get("status","scheduled")).casefold() not in {"scheduled","pre_game","pregame"}:
            continue
        requested+=1
        found,error=fetch_event(event,str(game.get("home_team","")),str(game.get("away_team","")),session=session)
        rows.extend(found)
        if error: errors.append({"event_id":event,"error":error})
        if pause_seconds: time.sleep(pause_seconds)
    books=Counter(q["book"] for q in rows)
    return {"provider":"ESPN public Core API","date_et":schedule.get("date"),
        "retrieved_at_utc":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
        "authentication_required":False,"games_requested":requested,
        "games_with_quotes":len({q["event_id"] for q in rows}),"quote_count":len(rows),
        "book_counts":dict(books),"quotes":rows,"errors":errors,
        "limitations":["ESPN public endpoints are undocumented and may change or rate-limit requests.",
        "ESPN may expose only selected books, games, or markets.",
        "Retrieval time is not a sportsbook update time; retrieval-only rows are ineligible for automated wagers."]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--schedule",default="data/todays-schedule.json")
    parser.add_argument("--output",default="data/market-quotes.json")
    args=parser.parse_args()
    schedule=json.loads(Path(args.schedule).read_text(encoding="utf-8"))
    data=collect(schedule)
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:data[k] for k in ("date_et","games_requested","games_with_quotes","quote_count","book_counts","errors","limitations")},indent=2))
    return 0
if __name__=="__main__": raise SystemExit(main())
