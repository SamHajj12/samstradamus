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
