import sys, unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"models"))
from espn_public_odds import normalize_provider_record, normalize_odds_collection
from market_quotes import choose_quote
NOW=datetime(2026,12,22,18,0,tzinfo=timezone.utc)
class FakeResponse:
    def __init__(self,p): self.p=p
    def raise_for_status(self): pass
    def json(self): return self.p
class FakeSession:
    def __init__(self,d): self.d=d
    def get(self,url,**kwargs): return FakeResponse(self.d[url])
class ESPNTests(unittest.TestCase):
    def record(self):
        return {"provider":{"id":"19","name":"DraftKings","priority":1},
        "lastModified":"2026-12-22T17:55:00Z","spread":-4.5,"overUnder":141.5,
        "homeTeamOdds":{"spreadOdds":-110},"awayTeamOdds":{"spreadOdds":-110},
        "overOdds":-112,"underOdds":-108}
    def test_actual_espn_camelcase_schema_normalizes_all_sides(self):
        rows=normalize_provider_record(self.record(),event_id="123",home_team="Home",away_team="Away",retrieved_at=NOW)
        self.assertEqual(len(rows),4)
        self.assertEqual({q["market"] for q in rows},{"spread","total"})
        self.assertEqual({q["selection"] for q in rows},{"Home","Away","Over","Under"})
        self.assertEqual({q["book"] for q in rows},{"draftkings"})
        self.assertEqual({q["line"] for q in rows if q["market"]=="spread"},{-4.5,4.5})
    def test_provider_timestamp(self):
        q=normalize_provider_record(self.record(),event_id="123",home_team="H",away_team="A",retrieved_at=NOW)[0]
        self.assertEqual(q["timestamp_basis"],"provider_updated_at")
        self.assertEqual(q["captured_at"],"2026-12-22T17:55:00Z")
    def test_retrieval_only_is_not_wager_eligible(self):
        r=self.record(); r.pop("lastModified")
        rows=normalize_provider_record(r,event_id="123",home_team="H",away_team="A",retrieved_at=NOW)
        self.assertTrue(all(q["timestamp_basis"]=="retrieved_at_only" for q in rows))
        self.assertIsNone(choose_quote(rows,"spread",now=NOW,event_id="123",selection="H",line=-4.5))
    def test_unknown_book_is_preserved(self):
        r=self.record(); r["provider"]["name"]="Regional Sportsbook"
        q=normalize_provider_record(r,event_id="123",home_team="H",away_team="A",retrieved_at=NOW)[0]
        self.assertEqual(q["book"],"other"); self.assertEqual(q["provider_name"],"Regional Sportsbook")
    def test_collection_resolves_provider_reference(self):
        ref="https://example.test/odds"
        rows=normalize_odds_collection({"items":[{"$ref":ref}]},event_id="123",home_team="H",away_team="A",
            retrieved_at=NOW,session=FakeSession({ref:self.record()}))
        self.assertEqual(len(rows),4)
    def test_inline_provider_item(self):
        rows=normalize_odds_collection({"items":[self.record()]},event_id="123",home_team="H",away_team="A",
            retrieved_at=NOW,session=FakeSession({}))
        self.assertEqual(len(rows),4)
    def test_bad_payload(self):
        with self.assertRaises(ValueError):
            normalize_odds_collection({},event_id="1",home_team="H",away_team="A",retrieved_at=NOW,session=FakeSession({}))
if __name__=="__main__": unittest.main()
