# Schedule and projection pipeline (current rebuild)

## Schedule reconciliation

`models/schedule_reconcile.py` accepts rows from independently collected
schedule sources. Every row must explicitly identify date, home and away
teams, men's gender, Division I, and game status. It merges duplicate
observations, excludes canceled/final games, and flags conflicting tip times
or venues. It does not infer missing gender/division or claim full national
coverage from partial inputs.

## Game projections

`models/game_projection.py` applies an 80% season / 20% last-five blend to
adjusted season offense/defense and raw last-five offense/defense. Pace is the
average of the two teams' adjusted tempo values. Expected efficiency uses the
snapshot's national average. The published home-court estimate is applied
only when the game is not marked neutral.

Output includes projected score, home spread, total, pace, rating snapshot
dates, and explicit flags for missing player availability. The output is a
baseline projection, not a validated betting edge. A priced market quote is
still required before any wager can be considered.

## Current limitation

These modules are deterministic functions, not yet a connected live
schedule/odds collection workflow. Schedule source adapters, national coverage
checks, injury research, market quote collection, independent candidate
ranking, ledger writing, and verified Pages deployment remain separate
implementation steps. No official pick is created by these modules.


## Public schedule adapter

`scripts/fetch_ncaa_schedule.py` downloads the public SportsDataverse NCAA
men's basketball schedule snapshot and current-season team crosswalk. It
filters today's rows to the D-I team crosswalk and writes a source-stamped JSON
file. The output can be passed directly to `scripts/run_slate_analysis.py`.

The documented NCAA schedule schema does not include a verified venue,
neutral-site flag, tip time, or live game status. The adapter therefore marks
venue/neutral information as unverified and cannot distinguish in-progress
from completed scores. This feed is useful for a first schedule adapter, not
proof of complete or live national coverage.

Home-court adjustment is now applied only when `home_venue_verified` is true
and the game is not neutral. If the venue cannot be verified, no home-court
adjustment is applied.


## Schedule diagnostics and status handling

The NCAA adapter now accepts the feed's supported date/home/away column
aliases, resolves home/away values by either crosswalk team name or ID, and
records unmatched source team values. It uses explicit source status values
when available (live/in-progress, final, canceled, postponed); if only both
scores are present and no status is supplied, it treats the row as final.
The adapter reports source rows for the requested date and the actual schedule
column names to make upstream schema changes visible.

## Backtest discipline

`models/backtest_metrics.py` scores archived predictions only when they are
explicitly marked as captured before tip and have final scores. It reports
total and margin mean absolute error, plus Brier score and log loss when
home-win probabilities exist. It does not generate historical predictions or
claim profitability. Meaningful validation still requires chronological,
out-of-sample predictions and a comparison with market baselines.


## Current-day scoreboard source

The daily adapter now queries ESPN's public men's college basketball scoreboard
for the requested Eastern calendar date (groups=50, limit=500), then filters
events to teams matched against the SportsDataverse D-I crosswalk. ESPN events
are preferred for current-day status and venue; SportsDataverse archive rows
fill gaps. Matchups are deduplicated, and the report distinguishes
`current_scoreboard_rows_present`, `archive_rows_only`, and source failure or
coverage gaps. ESPN's endpoint is undocumented and may change; a successful
HTTP request is not by itself proof of full national coverage. Monitor the
returned event count, D-I matches, and team coverage before using the slate
for projections or picks.

## ESPN / NCAA identifier bridge

ESPN scoreboard team IDs are not stats.ncaa.org team IDs. The current adapter
uses SportsDataverse's `mbb_team_aliases.parquet` NCAA school-ID bridge to map
ESPN IDs onto the season-specific NCAA D-I team crosswalk. It filters aliases
to the NCAA source and school-ID rows, then requires the NCAA ID to exist in
the season's D-I team list. Exact-name matching remains only as a fallback
when no bridge entry exists. The live adapter must still be verified against
actual scoreboard events; a successful request with zero matched games is a
coverage failure, not an empty slate confirmation.
