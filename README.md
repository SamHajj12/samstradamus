# Samstradamus — The Sports Betting Oracle

Public dashboard for official model selections, verified results, and transparent performance tracking across NFL and men's NCAA Division I college basketball.

The public ledger records model picks, not claims that a personal wager was placed. Official selections are tracked with their date, market, line, odds, stake convention, and pending or graded result.

The college basketball spread process and totals process are evaluated separately. The experimental totals-model redesign and validation plan are documented in [TOTALS_MODEL_V2.md](./TOTALS_MODEL_V2.md).

## Totals model implementation

A first reproducible Monte Carlo prototype is in [models/totals_model.py](./models/totals_model.py), with an example input and automated unit tests. It simulates possession-level scoring outcomes, calibrates the event distribution to opponent-adjusted efficiency baselines, and compares the resulting total distribution with an optional market line.

**Important:** this is prototype software, not a validated betting model. It does not fetch team ratings, injuries, lineups, or DraftKings prices. Inputs must be verified pregame snapshots. The model must pass historical walk-forward and holdout evaluation before it is described as validated or used as a proven edge.

## Market data integration\n\nAn optional TheRundown V2 adapter fetches timestamped main-game spreads and totals from supported books. Configure the `THERUNDOWN_API_KEY` GitHub Actions secret to run the manual [Collect NCAA market quotes](./.github/workflows/collect-market-quotes.yml) workflow. The initial free-tier request scope is DraftKings, FanDuel, and BetMGM; the adapter is provider-specific only at the ingestion boundary and emits the common quote schema. It does not publish picks or create probabilities. See [MARKET_QUOTES.md](./MARKET_QUOTES.md).\n\nWebsite: https://samhajj12.github.io/samstradamus/
