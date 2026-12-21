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
