# Samstradamus College Basketball Totals Model — Version 2

**Status:** Experimental specification, effective December 9, 2026  
**Scope:** Full-game men's NCAA Division I totals only. The existing spread process is kept separate and unchanged.

This document defines the totals process. It does not retroactively alter historical picks, results, or projections. New totals selections should be labeled `totals-v2-experimental` in internal analysis until the validation gates below are met.

## 1. Design principles

1. Build an independent score distribution from team and matchup data before looking at the sportsbook total.
2. Estimate possessions and points per possession separately. Do not project totals by adding raw points-per-game averages.
3. Use opponent-adjusted, possession-based inputs and account for uncertainty.
4. Avoid double-counting correlated statistics. Four Factors and shot-profile variables should enter a jointly estimated model, not be added as unrelated point adjustments.
5. Compare the full simulated score distribution with the exact available DraftKings line and price.
6. Keep the spread model separate. Do not transfer spread picks or spread confidence into totals.
7. Preserve a complete audit trail and report missing inputs. Never fabricate a line, injury, projection, or probability.

## 2. Data required for each matchup

### Team-level inputs
- Adjusted offensive efficiency and adjusted defensive efficiency, in points per 100 possessions.
- Adjusted tempo / expected possessions, strength of schedule, and opponent-adjusted recent performance.
- Effective field-goal percentage, turnover rate, offensive-rebound rate, and free-throw rate, for and against.
- Three-point attempt rate and accuracy; opponent three-point volume and accuracy allowed.
- Two-point / rim attempt share and efficiency; opponent interior defense and rim protection.
- Free-throw accuracy and foul rates where reliably available.
- Home/away splits only as a shrunk secondary signal, not as a replacement for opponent-adjusted ratings.

### Availability and context
- Confirmed injuries, suspensions, expected starters, minutes restrictions, transfers and role changes.
- Player minutes and usage, on/off or lineup impact when sufficiently supported.
- Rest days, travel distance/time zones, back-to-back or congested schedule, and venue.
- Recent results with regression toward season and opponent-adjusted baselines.

### Market snapshot
- Exact DraftKings game total and Over/Under prices, with capture time.
- Closing total and closing prices when available.
- Record whether the price is unavailable, stale, or from another sportsbook. Never substitute another book while labeling it DraftKings.

## 3. Independent baseline projection

### 3.1 Expected possessions

Start with the interaction of both teams' adjusted tempos, then adjust for matchup-specific pace effects and availability. The initial baseline is a symmetric blend of the two adjusted tempo estimates. The blend and any matchup adjustments must be calibrated on historical games, not selected to fit the current market.

Model possessions as a distribution, not just a single fixed number. Account for team pace variance and game-state effects.

### 3.2 Expected points per possession

For each offense, establish a baseline from its opponent-adjusted offensive efficiency against the opposing adjusted defense, expressed relative to the current Division I scoring environment. Apply only empirically estimated residual adjustments for:
- Shot mix and shot quality (three-point, rim/two-point, and other attempts).
- Opponent suppression of those shot types.
- Turnovers and live-ball turnover conversion.
- Offensive rebounds and second-chance opportunities.
- Foul drawing, free-throw attempts and free-throw accuracy.
- Confirmed lineup/availability changes.

Use a regularized, historically trained model to combine these related factors. Do not add separate hand-tuned bonuses for eFG%, three-point percentage, offensive rebounds, and free throws on top of an efficiency rating if those effects are already represented in that rating. Document the training window and coefficients for every deployed model version.

### 3.3 Recent form and schedule strength

Recent form is a small, shrunk update to season-long opponent-adjusted ratings. Weight games by possessions and opponent quality. Do not overreact to a handful of games, hot shooting streaks, or a single blowout. Use a pregame-only rating snapshot to prevent data leakage.

### 3.4 Availability adjustment

Estimate the effect of a missing or limited player through expected minutes, role, usage, replacement quality, and lineup data. If reliable player-level evidence is absent, widen the uncertainty interval and flag the input rather than assigning an invented point adjustment.

## 4. Full-game score simulation

Once possession and scoring-efficiency distributions are estimated, simulate both teams' possession outcomes using team-specific event rates. The simulation should represent:
- Turnovers and live-ball/dead-ball outcomes.
- Two-point and three-point attempts, makes and misses.
- Offensive rebounds and second-chance sequences.
- Fouls, free throws, and end-of-half possessions.
- Late-game pace changes, intentional fouling and substitutions.
- Overtime, because standard full-game totals generally include overtime.

Run enough simulations for stable probabilities and report simulation error. Produce:
- Mean and median total.
- Distribution / standard deviation and useful prediction intervals.
- Probability Over, Under, and Push at the exact market number.
- Probability of key landing zones around common totals.
- Separate team score means and projected possessions.

A single projected total is not sufficient evidence for a wager.

## 5. Market comparison and expected value

Only compare against a current, verifiable DraftKings price. Convert American odds to decimal payout and calculate expected value per unit risked:

- For negative odds `-a`, net profit on a one-unit win is `100/a`.
- For positive odds `+b`, net profit on a one-unit win is `b/100`.
- EV = P(win) × net win profit − P(loss) × 1. A push contributes zero.

Report break-even probability, model probability, estimated EV, projection-to-line difference, and sensitivity to a half-point / one-point line move. Account for pushes explicitly. Do not treat a raw points difference as an EV estimate.

Select the best-supported total independently of the spread category. A small edge is not an automatic pass, but the report must distinguish a thin edge from a robust one and state when the price has erased the advantage.

## 6. Quality controls and uncertainty

For every game with a verifiable total:
- Save the pre-market independent projection before comparing it with DraftKings.
- Record data timestamps and missing inputs.
- Flag low-confidence injury, tempo, or lineup assumptions.
- Widen uncertainty when data quality is poor.
- Check for inconsistent or stale lines.
- Do not silently exclude a game from the slate.
- Do not use published picks, betting cards, consensus, or another model's recommendation to choose or rank a selection.

For the daily report, state the full Division I slate count, number with verified DraftKings totals, number actually modeled, and every game that could not be modeled with the reason.

## 7. Validation plan

The totals model remains **experimental** until it passes a chronological, out-of-sample evaluation.

1. Build a historical game dataset using only information available before each tip.
2. Use walk-forward / season-based splits. Never randomly mix future games into training data.
3. Keep a final holdout period untouched during feature selection and tuning.
4. Compare against simple baselines: market total, adjusted-efficiency × tempo baseline, and the previous totals method where its inputs can be reconstructed.
5. Evaluate mean absolute error and calibration of Over/Under probabilities, not just win rate.
6. Track closing-line value: opener/selection line versus closing line, with price and timestamp.
7. Report performance by probability bucket, line movement, conference, pace, and data completeness.
8. Use confidence intervals; eight historical picks are not enough to validate a model.
9. Do not tune the model to recover past losing picks or retroactively relabel historical selections.

## 8. Official pick tracking

The GitHub ledger remains the sole public record. Record one official spread and one official total when supported, on different games when possible, with exact market, line, odds, date, and pending status. Use the existing one-unit convention. A model pick is not a claim that a personal wager was placed.

For new totals picks, retain the model version and, where the ledger/site supports it, the pregame projection, probability, EV, and closing line as audit metadata. Historical entries remain unchanged.

## 9. Release gate

Before calling the totals model validated:
- Complete data coverage and reproducible pregame feature snapshots exist.
- The simulation is tested and reproducible.
- Probability calibration is measured on out-of-sample games.
- Closing-line value is tracked.
- The holdout results are disclosed, including failures and uncertainty.

Until then, publish the best available independently modeled total with an explicit **experimental** label and honest confidence; do not describe the model as proven or claim that the redesign has fixed the record.
