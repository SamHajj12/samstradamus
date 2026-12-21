# Samstradamus — The Sports Betting Oracle

Public dashboard for official model selections, verified results, and transparent performance tracking across NFL and men's NCAA Division I college basketball.

The public ledger records model picks, not claims that a personal wager was placed. Official selections are tracked with their date, market, line, odds, stake convention, and pending or graded result.

The college basketball spread process and totals process are evaluated separately. The experimental totals-model redesign and validation plan are documented in [TOTALS_MODEL_V2.md](./TOTALS_MODEL_V2.md).

## Totals model implementation

A first reproducible Monte Carlo prototype is in [models/totals_model.py](./models/totals_model.py), with an example input and automated unit tests. It simulates possession-level scoring outcomes, calibrates the event distribution to opponent-adjusted efficiency baselines, and compares the resulting total distribution with an optional market line.

**Important:** this is prototype software, not a validated betting model. It does not fetch team ratings, injuries, lineups, or DraftKings prices. Inputs must be verified pregame snapshots. The model must pass historical walk-forward and holdout evaluation before it is described as validated or used as a proven edge.

## College basketball rebuild: data and decision pipeline

The rebuild branch adds a staged pipeline for schedule reconciliation, game projections, quote validation, candidate valuation, and retrospective metric calculation:

- [Schedule reconciliation and projection](./SCHEDULE_AND_PROJECTION.md) describes the current schedule normalization and baseline projection rules.
- [Market quote contract](./MARKET_QUOTES.md) defines required quote fields, freshness limits, and book priority. It validates supplied quotes; it does **not** scrape sportsbooks or provide live prices.
- [`models/market_value.py`](./models/market_value.py) evaluates a candidate only against a matching, priced quote and ranks spread and total candidates independently. It does not manufacture a probability from a score projection.
- [`models/backtest_metrics.py`](./models/backtest_metrics.py) reports metrics only for archived pregame predictions explicitly marked as captured before tip. It does not create historical predictions or establish profitability.

### Current operational boundary

The manual [Build NCAA daily slate report](./.github/workflows/daily-slate-report.yml) workflow fetches and reconciles the public schedule and produces a slate-analysis artifact. It is a diagnostic report, not a pick publisher. It does not write to the public bets ledger or deploy the site.

A publishable wager still requires a defensible probability, a fresh and traceable priced quote for the same event and market, and a positive expected-value screen. If the price or probability is unavailable, the correct output is no wager. Missing injury information is reported as unknown rather than silently guessed.

Personal wagers and model selections are separate records. No personal wager is recorded unless its exact selection, line, odds received, and stake are explicitly supplied.

Website: https://samhajj12.github.io/samstradamus/
