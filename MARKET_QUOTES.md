# Market quote input contract

Samstradamus evaluates spreads and totals independently. The book preference is
DraftKings first, then FanDuel, BetMGM, Caesars, and finally a clearly labeled
consensus source. A preferred book is not mandatory: a fresh, valid quote from
an available alternate can qualify. Freshness is checked before book priority,
so stale DraftKings prices never outrank current alternate-book prices.

## TheRundown V2 adapter

`models/therundown_adapter.py` converts TheRundown's V2 event/market/participant/
line/price response into the Samstradamus quote schema.
`scripts/fetch_market_quotes.py` requests full-game main spreads and totals
for men's NCAAB (sport ID 5), defaulting to affiliate IDs 19 (DraftKings),
23 (FanDuel), and 22 (BetMGM). A paid account can add other supported IDs such
as 35 (Caesars) through `THERUNDOWN_AFFILIATE_IDS`.

The adapter preserves each sportsbook price's own `updated_at` as
`captured_at`; the collector's retrieval timestamp is stored separately.
Closed prices, non-main lines, unsupported books, invalid American prices,
and non-full-game markets are ignored. The collector requires
`THERUNDOWN_API_KEY` and writes a timestamped snapshot to
`data/market-quotes.json`. No API key is committed to the repository.

The provider currently advertises a free NCAAB tier with pregame moneyline,
spread, and total prices from DraftKings, FanDuel, and BetMGM, delayed by five
minutes. Coverage varies by game. A delayed feed can still fail the model's
20-minute per-quote freshness rule if the book's own last-update timestamp is
older. The free tier is suitable for initial integration tests, not a
guarantee of uninterrupted coverage or real-time execution. Check provider
terms and plan limits before any public display or commercial use.

## Quote eligibility

A quote must include the event ID, market, selection, book, numeric line,
American price, and timezone-aware sportsbook capture timestamp. Spread
quotes identify the team; total quotes identify Over or Under. A quote older
than 20 minutes is ineligible by default. The newest eligible quote from the
highest-priority available book is selected for the matching event, market,
and selection. A price fetched now is not necessarily a price updated now.

This adapter only validates and selects supplied quotes. It does not create
model probabilities, recommendations, consensus prices, or expected value.
A candidate must match the exact event, market, side, line, and price used by
the probability calculation. If no valid quote or defensible probability
exists, the correct output is no wager.
