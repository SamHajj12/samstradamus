#!/usr/bin/env python3
"""Inspect The Odds Gap's no-key assistant board without retaining raw odds."""
from __future__ import annotations
import argparse, json, os
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

BOARD_URL = "https://theoddsgap.com/assistant/v1/board"
USER_AGENT = "Samstradamus/1.0 (personal model research)"

def _game_list(value):
    if isinstance(value, dict):
        games = value.get("games")
        if isinstance(games, list) and all(isinstance(x, dict) for x in games):
            return games
        for child in value.values():
            found = _game_list(child)
            if found is not None: return found
    elif isinstance(value, list):
        if value and all(isinstance(x, dict) for x in value):
            if any(any(k in x for k in ("sport","league","home","away","matchup")) for x in value):
                return value
        for child in value:
            found = _game_list(child)
            if found is not None: return found
    return None

def _label(game):
    for key in ("sport","league","sport_name","league_name","competition"):
        value=game.get(key)
        if isinstance(value,str) and value.strip(): return value.strip()
    return "unknown"

def _is_ncaab(label):
    value=label.casefold().replace("_"," ").replace("-"," ")
    return ("ncaab" in value or "college basketball" in value
            or "mens college basketball" in value or "men's college basketball" in value)

def inspect_board(payload):
    if not isinstance(payload,dict): raise ValueError("Board response must be a JSON object")
    games=_game_list(payload)
    if games is None: raise ValueError("Board response did not contain a recognizable games array")
    counts=Counter(_label(game) for game in games)
    ncaab=[game for game in games if _is_ncaab(_label(game))]
    sample=ncaab[0] if ncaab else (games[0] if games else {})
    market_keys=sorted({key for game in ncaab for key in game
        if any(token in key.casefold() for token in ("market","odds","spread","total","price"))})
    return {
        "source":"The Odds Gap assistant board","endpoint":BOARD_URL,
        "authentication_required":False,
        "as_of":payload.get("as_of") or payload.get("last_updated"),
        "live_url":payload.get("live_url") or payload.get("page"),
        "attribution":payload.get("attribution"),"license":payload.get("license"),
        "top_level_keys":sorted(payload.keys()),"games_count":len(games),
        "sport_counts":dict(sorted(counts.items())),"ncaab_games_count":len(ncaab),
        "sample_game_field_names":sorted(sample.keys()),
        "ncaab_market_field_names":market_keys,"raw_odds_retained":False,
        "limitations":[
            "Summary-level best-price board only; not a full per-book odds archive.",
            "Source timestamp must be present and fresh before any quote can be used.",
            "No third-party picks or projections are consumed.",
            "Raw odds are not committed, uploaded, or republished."
        ]}

def fetch_board(session=requests):
    response=session.get(BOARD_URL,headers={"User-Agent":USER_AGENT,"Accept":"application/json"},timeout=30)
    response.raise_for_status()
    return response.json()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only-et-window",action="store_true")
    args=parser.parse_args()
    now_et=datetime.now(ZoneInfo("America/New_York"))
    if args.only_et_window and now_et.hour not in (11,12):
        print(f"Skipped: outside the 11:30 AM / 12:30 PM ET windows (current ET hour {now_et.hour}).")
        return 0
    summary=inspect_board(fetch_board())
    print(json.dumps(summary,indent=2,sort_keys=True))
    lines=[
        "## The Odds Gap public board — no signup or API key","",
        f"- Source timestamp: {summary.get('as_of') or 'not supplied'}",
        f"- NCAAB games on board: {summary['ncaab_games_count']}",
        f"- Total games returned: {summary['games_count']}",
        "- Authentication required: No","- Raw odds retained: No",
        f"- Source page: {summary.get('live_url') or BOARD_URL}",
        "- Attribution: The Odds Gap","",
        "Observed market field names (no prices): "+", ".join(summary["ncaab_market_field_names"]),
        "","Coverage diagnostic only; it does not create picks or publish odds."
    ]
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as handle:
            handle.write("\n".join(lines)+"\n")
    return 0

if __name__=="__main__": raise SystemExit(main())
