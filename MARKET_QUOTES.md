# Market quote input contract

Samstradamus uses this source priority for each game's spread and total,
independently:

1. DraftKings
2. FanDuel
3. BetMGM
4. Caesars
5. A clearly labeled consensus quote

A quote must include the event ID, market, book, numeric line, American price,
and timezone-aware capture timestamp. Spread quotes must also identify the
team/selection. A quote older than 20 minutes is ineligible by default.
The newest eligible quote from the highest-priority available book is selected.
A stale DraftKings quote does not beat a current alternate-book quote.

This module only validates and selects supplied quotes. It does not scrape
sportsbook pages or imply that a publicly viewable page permits automated
collection. The collector must use a permitted source and preserve the
book/source label. If no valid quote exists, the market remains unpriced and
cannot become an official wager.
