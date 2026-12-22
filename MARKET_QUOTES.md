# Market quote input contract

Samstradamus evaluates spreads and totals independently. The book preference is
DraftKings first, then FanDuel, BetMGM, Caesars, and finally a clearly labeled
consensus source. DraftKings is preferred but not mandatory. Freshness is
checked before book priority, so stale DraftKings prices never outrank current
alternate-book prices.

## Primary public-site feed: The Odds API V4

`models/odds_api_adapter.py` converts The Odds API's event/bookmaker/market/
outcome response into the common Samstradamus quote schema.
`scripts/fetch_odds_api_quotes.py` requests NCAAB (sport key
`basketball_ncaab`) full-game spreads and totals for the requested Eastern
calendar day. It asks for DraftKings, FanDuel, BetMGM, and Caesars where
available and uses the sportsbook/market update timestamp as `captured_at`.

Configure the `THE_ODDS_API_KEY` GitHub Actions secret and manually run
[Collect NCAA market quotes](./.github/workflows/collect-market-quotes.yml).
The published free tier currently includes 500 credits/month, all sports,
most bookmakers, and all betting markets. With two markets and up to ten
requested bookmakers (one bookmaker-region equivalent), the documented
current-odds cost is approximately two credits per daily snapshot. Check
returned quota headers and actual coverage rather than assuming every book
prices every game.

The collector writes a temporary `data/market-quotes.json` on the Actions
runner. The workflow publishes only a sanitized coverage summary and deletes
the raw snapshot; it does not upload or commit a bulk quote file. The provider
terms allow display in websites/apps and derived model outputs, but prohibit
redistributing raw odds as a standalone feed or downloadable bulk data.

## Optional internal adapter: TheRundown V2

`models/therundown_adapter.py` and `scripts/fetch_market_quotes.py` remain
available for internal experiments. The provider describes its free NCAAB tier
as internal or personal use and reserves public-facing odds display for paid
plans. Do not use the free-tier TheRundown feed as the source for public
Samstradamus picks or public raw quote artifacts unless the applicable plan
and terms explicitly permit that use.

## Quote eligibility

A quote must include the event ID, market, selection, book, numeric line,
American price, and timezone-aware sportsbook capture timestamp. Spread
quotes identify the team; total quotes identify Over or Under. A quote older
than 20 minutes is ineligible by default. The newest eligible quote from the
highest-priority available book is selected for the matching event, market,
side, and line. A price fetched now is not necessarily a price updated now.

Candidate valuation additionally requires the exact event, market, side, line,
and price used by the model probability calculation. Point projections alone
are not probabilities. If no valid quote or defensible probability exists,
the correct output is no wager.
