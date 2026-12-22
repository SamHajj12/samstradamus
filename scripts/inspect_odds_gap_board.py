#!/usr/bin/env python3
"""Inspect no-key The Odds Gap board and NCAAB spread/total widgets without retaining prices."""
from __future__ import annotations
import argparse, json, os
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

BOARD_URL = "https://theoddsgap.com/assistant/v1/board"
WIDGET_URL = "https://theoddsgap.com/api/widget-data"
USER_AGENT = "Samstradamus/1.0 (personal model research)"

def _game_list(value):
    if isinstance(value, dict):
        games=value.get("games")
        if isinstance(games,list) and all(isinstance(x,dict) for x in games): return games
        for child in value.values():
            found=_game_list(child)
            if found is not None: return found
    elif isinstance(value,list):
        if value and all(isinstance(x,dict) for x in value):
            if any(any(k in x for k in ("sport","league","home","away","matchup")) for x in value):
                return value
        for child in value:
            found=_game_list(child)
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

def _nested_keys(game):
    result={}
    for key,value in game.items():
        if isinstance(value,dict):
            result[key]=sorted(value.keys())
        elif isinstance(value,list) and value and isinstance(value[0],dict):
            result[key]=sorted(value[0].keys())
    return result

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
        "sample_nested_field_names":_nested_keys(sample),
        "ncaab_market_field_names":market_keys,"raw_odds_retained":False,
    }

def inspect_widget(payload, market):
    if not isinstance(payload,dict): raise ValueError(f"{market} widget response must be a JSON object")
    games=payload.get("games")
    if not isinstance(games,list) or not all(isinstance(x,dict) for x in games):
        raise ValueError(f"{market} widget response did not contain a games array")
    sample=games[0] if games else {}
    return {
        "market":market,"sport":payload.get("sport"),
        "last_updated":payload.get("last_updated"),
        "games_count":len(games),"reported_count":payload.get("count"),
        "sample_game_field_names":sorted(sample.keys()),
        "sample_nested_field_names":_nested_keys(sample),
        "available_books_count":len(payload.get("available_books") or []),
        "raw_odds_retained":False,
    }

def _get_json(url, params=None, session=requests):
    response=session.get(url,params=params,headers={"User-Agent":USER_AGENT,"Accept":"application/json"},timeout=30)
    response.raise_for_status()
    return response.json()

def fetch_board(session=requests):
    return _get_json(BOARD_URL,session=session)

def fetch_widget(market,session=requests):
    return _get_json(WIDGET_URL,{"sport":"NCAAB","market":market,"limit":10},session=session)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only-et-window",action="store_true")
    args=parser.parse_args()
    now_et=datetime.now(ZoneInfo("America/New_York"))
    if args.only_et_window and now_et.hour not in (11,12):
        print(f"Skipped: outside the 11:30 AM / 12:30 PM ET windows (current ET hour {now_et.hour}).")
        return 0
    board=inspect_board(fetch_board())
    widgets={}
    for market in ("spread","total"):
        try:
            widgets[market]=inspect_widget(fetch_widget(market),market)
        except Exception as exc:
            widgets[market]={"market":market,"error":f"{type(exc).__name__}: {exc}"}
    summary={"board":board,"widgets":widgets,"authentication_required":False,
             "raw_odds_retained":False,"attribution":"The Odds Gap"}
    print(json.dumps(summary,indent=2,sort_keys=True))
    lines=[
        "## The Odds Gap public NCAAB board — no signup or API key","",
        f"- Board timestamp: {board.get('as_of') or 'not supplied'}",
        f"- NCAAB games on board: {board['ncaab_games_count']}",
        "- Authentication required: No","- Raw odds retained: No",
        f"- Board page: {board.get('live_url') or BOARD_URL}","",
        "| Market | Games returned (max 10) | Source update | Observed fields |",
        "|---|---:|---|---|",
    ]
    for market in ("spread","total"):
        item=widgets[market]
        lines.append(f"| {market} | {item.get('games_count','error')} | {item.get('last_updated','')} | {', '.join(item.get('sample_game_field_names',[]))} |")
    lines += ["","The widget endpoint reports best prices at the sportsbook-consensus line. This run records schema and coverage only; it does not retain prices or create picks."]
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as handle:
            handle.write("\n".join(lines)+"\n")
    return 0

if __name__=="__main__": raise SystemExit(main())
