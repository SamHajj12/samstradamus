# Samstradamus — The Sports Betting Oracle

Public dashboard for official model selections, verified results, and transparent performance tracking across NFL and men's NCAA Division I college basketball.

The public ledger records model picks, not claims that a personal wager was placed. Official selections are tracked with their date, market, line, odds, stake convention, and pending or graded result.

The college basketball spread process and totals process are evaluated separately. The experimental totals-model redesign and validation plan are documented in [TOTALS_MODEL_V2.md](./TOTALS_MODEL_V2.md).

## Totals model implementation

A first reproducible Monte Carlo prototype is in [models/totals_model.py](./models/totals_model.py), with an example input and automated unit tests. It simulates possession-level scoring outcomes, calibrates the event distribution to opponent-adjusted efficiency baselines, and compares the resulting total distribution with an optional market line.

**Important:** this is prototype software, not a validated betting model. It does not fetch team ratings, injuries, lineups, or sportsbook prices. Inputs must be verified pregame snapshots. The model must pass historical walk-forward and holdout evaluation before it is described as validated or used as a proven edge.

## Market data integration

The no-signup market-data diagnostic uses The Odds Gap's public NCAAB spread/total widgets, which require no account, subscription, API key, or GitHub secret. It now matches widget games to the current NCAA schedule using both teams and tip time, and checks the source timestamp against the 20-minute freshness rule. Quote values are processed in memory only; raw odds are not committed, uploaded, or republished. Derived public findings must credit The Odds Gap. The diagnostic is scheduled at 11:05 AM and 12:05 PM Eastern, ahead of the 11:30 AM and 12:30 PM model windows. See [MARKET_QUOTES.md](./MARKET_QUOTES.md).

## Daily slate baseline report

The full-slate NCAA baseline report is scheduled for 11:30 AM and 12:30 PM
Eastern. It fetches the current public D-I schedule and generates transparent
point projections as a downloadable GitHub Actions artifact. The scheduled
workflow uses a timezone-aware Eastern-hour gate to handle daylight saving
time. These projections remain explicitly unvalidated and do not create
official picks or ledger entries.

Website: https://samhajj12.github.io/samstradamus/

## Forecast archive and backtesting

Completed-game scores are archived separately under `data/slate-results/`. The daily results workflow refreshes `data/slate-backtest-latest.json` by matching those scores to timestamped forecasts in `data/slate-history/`. Only forecasts marked as captured before tip by the baseline report count toward its accuracy metrics; missing tip times and in-progress captures are excluded. The integrated-pipeline evaluator applies a stricter independent check of timezone-aware per-game capture and tip timestamps. The report measures baseline point-forecast accuracy only, not betting edges or calibrated probabilities.

The same results workflow also refreshes `data/pipeline-backtest-latest.json` from
timestamped integrated pipeline snapshots in `data/pipeline-history/`. Each
integrated projection records its capture timestamp and whether the scheduled
tip time proves it was captured pregame. Missing, invalid, or timezone-free tip
times and in-progress/post-tip captures are excluded. For each completed game,
the evaluator scores only the latest verified pregame pipeline snapshot and
excludes conflicting final-score records. It reports total-score MAE and
spread-margin MAE; it does not infer probabilities, calculate expected value,
or claim betting profitability. Historical pipeline scoring begins only after
verified pipeline snapshots and final results have both accumulated.


## Integrated daily pipeline diagnostic

The daily slate workflow also runs `scripts/run_daily_pipeline.py` and uploads
`data/daily-pipeline-report.json` alongside the baseline report. It reconciles
the supplied schedule rows, validates the ratings snapshot date, projects
eligible games in deterministic batches of no more than ten, and records
game-level projection failures rather than silently dropping them.

The report includes PASS / PARTIAL / BLOCKED stage gates for schedule,
ratings, projections, spread quotes, total quotes, injuries, candidate ranking,
ledger review, and publication. The existing Odds Gap coverage workflow is diagnostic-only. A separate live
watchlist uses fresh widget quotes in memory, but the provider is capped at ten
games per market and reports best prices at a sportsbook-consensus line; it is
not treated as an exact full-slate sportsbook-price feed. Until complete exact
prices and defensible calibrated probabilities are connected, candidate
ranking, ledger review, and publication remain BLOCKED. This diagnostic never
creates official picks.

Run locally with:

```bash
python scripts/run_daily_pipeline.py \
  --schedule data/todays-schedule.json \
  --ratings data/cbb-team-ratings.json \
  --output data/daily-pipeline-report.json \
  --batch-size 10
```


## Research-only market watchlist

The next-stage quote matcher is available in
`models/candidate_watchlist.py` and can be run with
`scripts/run_market_watchlist.py` when an exact quote snapshot is supplied.
The input JSON must contain a `quotes` array. Each quote must include a
unique quote ID, game date and teams, market type (`spread` or `total`),
sportsbook, line, American price, and timezone-aware capture timestamp.
Spread lines use the home-team handicap convention (for example, a home
favorite is a negative line).

The matcher rejects stale, future-dated, duplicate, invalid, and unmatched
quotes. It ranks only by absolute point difference between the unvalidated
baseline projection and the supplied line. American prices are validated but
not written to the output. This is a research watchlist—not a probability
model, expected-value calculation, betting recommendation, or official-pick
generator.

Example:

```bash
python scripts/run_market_watchlist.py \\
  --games data/daily-pipeline-report.json \\
  --quotes data/market-quotes.json \\
  --output data/market-watchlist-report.json
```


## Probability calibration and release gate

A separate chronological calibration evaluator is now available in
`models/probability_calibration.py`. It accepts archived probabilities that
were recorded before the event, splits them by capture time, fits Platt scaling
on the earlier training period, and evaluates the later holdout period using
Brier score, log loss, and 10-bin expected calibration error. It rejects
duplicate event/market/selection records, timezone-free timestamps, invalid
probabilities, and non-binary outcomes.

The default release minimum is 200 training records and 100 holdout records.
Calibration is released only if all three holdout metrics are no worse than the
raw model. A passing single split is still not production certification:
rolling-season and market-segment checks are required. The current repository
does not yet contain a verified probability/outcome archive, so the daily
pipeline's `probabilities_calibrated` gate remains BLOCKED.

To assess a verified archive, place records in
`data/probability-history.json` using a top-level `records` array. Each
record requires `event_id`, `market`, `selection`, `captured_at_utc`,
`probability`, and binary `outcome`. Then run:

```bash
python scripts/assess_probability_calibration.py
```

The output is a diagnostic report. It does not create picks. Do not populate
the archive with postgame or reconstructed probabilities; only genuinely
captured pregame predictions and verified final outcomes qualify.


## Live market watchlist (partial coverage only)

The daily slate workflow now attempts
`scripts/run_live_market_watchlist.py` after baseline projections. It fetches
The Odds Gap's public NCAAB spread and total widgets, uses the provider's
source-updated timestamp, and requires an unambiguous team-and-tip-time match
to the current NCAA schedule. It compares each eligible side/line with the
corresponding baseline projection and writes only derived point-gap diagnostics
and coverage counts. Raw American prices and market lines are processed in
memory and are not written to the report.

This is **not a complete sportsbook board**: the public widget is limited to
10 games per market and returns best prices at the sportsbook-consensus line.
The report explicitly marks coverage as
`PARTIAL_WIDGET_LIMIT_10`; it never claims that the whole slate has been
priced. See [The Odds Gap](https://theoddsgap.com/) for source attribution and
the [market quote contract](./MARKET_QUOTES.md).

The market watchlist is non-actionable. It does not calculate probabilities or
expected value, and it does not create official picks. The daily workflow
continues even if the external widget is unavailable.


## Published-pick provenance

The daily slate workflow builds `data/pick-provenance-latest.json` from the
official college basketball ledger. A pick is labeled traceable only when it
includes a model version, source report ID, timezone-aware capture timestamp,
market snapshot ID, and projection payload. Older rows are retained and labeled
`legacy_unverified`; the report does not infer their model version.

The public site labels ledger entries with their recorded model version or
`Legacy · source unverified`. This is provenance disclosure, not a claim that
a traceable model is validated. The daily pipeline does not auto-publish
official picks: exact market coverage, verified availability, and released
calibrated probabilities remain prerequisites for any future automated
selection path.

## Daily shadow candidate observations

The daily workflow also writes `data/shadow-candidate-report.json` and
uploads it with the slate artifacts. It preserves research-only projection-gap
observations from the capped public market watchlist, records the market
coverage timestamps and the release gates that remain blocked, and labels
every observation `SHADOW_ONLY_NOT_ACTIONABLE`. It does not rank official
picks, calculate probabilities or expected value, or write to either picks
ledger. Observations must be matched to verified final outcomes before they
can contribute to a historical evaluation.


## Daily input-quality audit

The daily slate workflow also runs `scripts/audit_daily_inputs.py` and uploads
`data/input-quality-audit.json`. It checks ratings snapshot age, per-source
manifest timestamps, scheduled-team rating coverage, timezone-aware tip times,
schedule conflicts, and whether neutral-site metadata was explicitly supplied.
Its overall status is PASS / PARTIAL / BLOCKED, with per-gate findings and
affected games. Missing neutral-site metadata is marked UNKNOWN rather than
silently assumed to be a home game. The audit is diagnostic and does not
change projections or create picks; PASS is not a claim of model accuracy or
betting edge.

Run locally with:

```bash
python scripts/audit_daily_inputs.py \
  --schedule data/todays-schedule.json \
  --ratings data/cbb-team-ratings.json \
  --output data/input-quality-audit.json
```
