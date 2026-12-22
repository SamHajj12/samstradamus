# Market quote input contract

Samstradamus evaluates spreads and totals independently. DraftKings remains the
preferred sportsbook when an eligible quote is available, but it is not
mandatory. Freshness is checked before book priority.

## No-signup market-data source

The current no-key diagnostic source is [The Odds Gap](https://theoddsgap.com/api-docs).
Its public, read-only endpoints require no account, subscription, API key, or
GitHub secret. The assistant board returns upcoming games and summary-level
best prices. The widget endpoint can request NCAAB spreads or totals, with at
most 10 games per request and prices at the sportsbook-consensus line. Both
return source timestamps; the assistant board also returns a source page link.
The public endpoints are refreshed hourly.

The source permits personal betting, research, and model use with attribution,
and permits publishing derived charts/findings with a link. It does not permit
republishing raw feeds, reselling data, or using the endpoint as another odds
product. Samstradamus therefore must not commit, upload, or display the raw odds
feed. Any derived public model findings using this source must credit
[The Odds Gap](https://theoddsgap.com/).

See the provider's current [API documentation](https://theoddsgap.com/api-docs)
and [usage policy](https://theoddsgap.com/data). This is a third-party source
for market prices only; its picks, projections, and betting recommendations
are never inputs to Samstradamus.

## ESPN odds endpoint limitation

ESPN remains a public schedule source. Its Core API has a documented odds
endpoint, but independent NCAA basketball tooling notes that men's college
basketball commonly returns an empty odds collection because ESPN does not
carry those lines. Therefore the ESPN Core odds endpoint is not treated as a
reliable NCAAB market feed. See the [ESPN Core API reference](https://py.sportsdataverse.org/docs/mbb/reference/core/game)
and the [hoopR implementation note](https://rdrr.io/cran/wehoop/src/R/espn_basketball_event_betting_helpers.R).

## Diagnostic and quote eligibility

The scheduled workflow fetches the current public NCAA D-I schedule, then
checks the NCAAB spread and total widgets at 11:05 AM and 12:05 PM Eastern,
shortly after the provider's hourly refresh and ahead of the 11:30 AM / 12:30 PM
model windows.
Quote values are normalized and evaluated in memory only. A quote must match
both teams and scheduled start time (within 15 minutes), and the source's
explicit last_updated timestamp must be no more than 20 minutes old. The
workflow records only counts, timestamps, and coverage diagnostics; raw prices
are not printed, committed, uploaded, or published. The widget endpoint is
limited to 10 games per market per request, so coverage is not assumed to
include the full slate. No high-frequency polling or bulk export is used.

Before a price can qualify for valuation, Samstradamus must verify:
- the exact game and team mapping;
- market, side, line, book, and American price;
- the source's explicit as_of timestamp and freshness;
- that the price is a sportsbook price, not a prediction-market quote, unless
  that market is deliberately supported as a separate market type.

Candidate valuation additionally requires an independently generated,
defensible Samstradamus probability and an exact matching quote. Point
projections alone are not probabilities. If no valid quote or calibrated
probability exists, the correct output is no wager.


## Quote-to-schedule matching

The public widget adapter is implemented in `models/odds_gap_adapter.py`.
It maps the provider's home/away or over/under best-price records to the
Samstradamus schedule only when both team names match after conservative
Unicode/punctuation normalization and the scheduled start times are within
15 minutes. For ESPN-sourced games, both official NCAA team names and ESPN
display names are retained. The matcher allows only a short trailing mascot
suffix (up to three tokens) and expands the standalone abbreviation "St" to
"State"; it does not use arbitrary substring or fuzzy matching. Ambiguous
matches are rejected. The provider's `last_updated`
timestamp is used as the quote timestamp; retrieval time is never substituted.
The existing 20-minute freshness check is applied before sportsbook priority.
The workflow emits coverage counts only and discards normalized quote values
after validation. It does not yet make picks or publish prices.
