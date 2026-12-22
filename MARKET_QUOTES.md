# Market quote input contract

Samstradamus evaluates spreads and totals independently. DraftKings is the
preferred book when its quote is available and fresh, but it is not mandatory.
Freshness is checked before book priority, so stale DraftKings prices never
outrank a fresh alternate.

## No-signup public source: ESPN

The default quote collector uses ESPN's publicly accessible men's college
basketball Core API. It requires no account, subscription, API key, or secret.
The schedule collector already uses ESPN's public scoreboard; the odds collector
uses each event's public Core API odds collection and resolves provider records.
See the documented ESPN odds endpoint in the SportsDataverse ESPN Core API
reference: https://sportsdataverse-py.sportsdataverse.org/docs/mbb/reference/core/game

The public endpoint is undocumented by ESPN and may change, rate-limit, omit
games, or expose only selected sportsbook providers. It is not a guaranteed
commercial odds feed. The collector reports coverage and errors instead of
pretending that missing odds exist. Provider names are preserved; DraftKings,
FanDuel, BetMGM, Caesars, and other books can be represented when ESPN supplies
them. No paid odds API, account, subscription, or API key is required.

## Timestamp discipline

If ESPN's odds record supplies a provider update timestamp, it is preserved as
`captured_at` with `timestamp_basis=provider_updated_at`. If no provider
timestamp exists, the collector records the retrieval time but labels it
`retrieved_at_only`. A retrieval timestamp does not prove the sportsbook
refreshed its line at that moment. Retrieval-only quotes are excluded from
automated quote selection until a provider timestamp is available.

## Quote eligibility

A quote must include the event ID, market, selection, book, numeric line,
American price, and timezone-aware timestamp. Spread quotes identify the team;
total quotes identify Over or Under. Quotes older than 20 minutes are ineligible.
The newest eligible quote from the highest-priority available book is selected
for the exact event, market, side, and line.

Candidate valuation additionally requires an independently generated,
defensible model probability and an exact matching quote. Point projections
alone are not probabilities. If no valid quote or calibrated probability
exists, the correct output is no wager.
