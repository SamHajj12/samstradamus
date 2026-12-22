"""Normalize publicly accessible ESPN men's college basketball odds records."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
import re
from market_quotes import validate_quote

CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball"

def _american(value: Any):
    try:
        n=float(str(value).strip().replace("+",""))
        return int(n) if n.is_integer() and n != 0 and abs(n) <= 10000 else None
    except (TypeError, ValueError):
        return None

def _book(raw):
    name=str(raw or "").strip()
    key=re.sub(r"[^a-z0-9]+","_",name.casefold()).strip("_")
    aliases={"draft_kings":"draftkings","draftkings":"draftkings","fan_duel":"fanduel",
             "fanduel":"fanduel","bet_mgm":"betmgm","betmgm":"betmgm",
             "caesars":"caesars","consensus":"consensus"}
    return aliases.get(key,"other"), name or "Unknown ESPN provider"

def normalize_provider_record(record, *, event_id, home_team, away_team, retrieved_at):
    if retrieved_at.tzinfo is None:
        raise ValueError("retrieved_at must include timezone")
    raw_provider=record.get("provider_name") or (record.get("provider") or {}).get("name")
    book, provider_name=_book(raw_provider)
    provider_stamp=(record.get("last_modified") or record.get("last_update")
                    or record.get("lastUpdate") or record.get("updated_at")
                    or record.get("update_time"))
    stamp=provider_stamp or retrieved_at.astimezone(timezone.utc).isoformat().replace("+00:00","Z")
    basis="provider_updated_at" if provider_stamp else "retrieved_at_only"
    retrieved=retrieved_at.astimezone(timezone.utc).isoformat().replace("+00:00","Z")
    def make(market, selection, line, price):
        odds=_american(price)
        if line is None or odds is None: return None
        raw={"event_id":str(event_id),"provider":"espn_public_core_api",
             "provider_name":provider_name,"market":market,"selection":selection,
             "book":book,"line":line,"odds":odds,"captured_at":stamp,
             "timestamp_basis":basis,"retrieved_at_utc":retrieved,
             "home_team":home_team,"away_team":away_team}
        try: result=validate_quote(raw)
        except (TypeError,ValueError): return None
        result.pop("_captured_dt",None)
        return result
    hs=record.get("home_team_odds_current_point_spread_value")
    aws=record.get("away_team_odds_current_point_spread_value")
    hp=record.get("home_team_odds_spread_odds") or record.get("home_team_odds_current_spread_american")
    ap=record.get("away_team_odds_spread_odds") or record.get("away_team_odds_current_spread_american")
    total=record.get("current_total_value") or record.get("over_under")
    rows=[make("spread",home_team,hs,hp),make("spread",away_team,aws,ap),
          make("total","Over",total,record.get("current_over_american") or record.get("over_odds")),
          make("total","Under",total,record.get("current_under_american") or record.get("under_odds"))]
    return [row for row in rows if row]

def _resolve_item(item, session):
    if any(k.startswith(("home_team_odds_","away_team_odds_","current_total","over_under")) for k in item):
        return item
    ref=item.get("$ref") or item.get("ref")
    if not ref: return None
    response=session.get(ref,timeout=25); response.raise_for_status()
    value=response.json()
    return value if isinstance(value,dict) else None

def normalize_odds_collection(payload, *, event_id, home_team, away_team, retrieved_at, session):
    if not isinstance(payload,dict) or not isinstance(payload.get("items"),list):
        raise ValueError("ESPN odds collection must contain an items array")
    rows=[]
    for item in payload["items"]:
        if not isinstance(item,dict): continue
        record=_resolve_item(item,session)
        if record:
            rows.extend(normalize_provider_record(record,event_id=event_id,home_team=home_team,
                         away_team=away_team,retrieved_at=retrieved_at))
    return rows
