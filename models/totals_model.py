"""Reproducible possession-outcome Monte Carlo engine for men's D-I game totals.

This is a research prototype. It requires pregame, opponent-adjusted team inputs.
It does not fetch data, infer injuries, or validate itself against historical games.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Team:
    name: str
    adj_off: float
    adj_def: float
    tempo: float
    tov_rate: float
    orb_rate: float
    three_rate: float
    three_pct: float
    two_pct: float
    ftr: float
    ft_pct: float
    tempo_sd: float = 2.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Team":
        required = ("name", "adj_off", "adj_def", "tempo", "tov_rate",
                    "orb_rate", "three_rate", "three_pct", "two_pct",
                    "ftr", "ft_pct")
        missing = [key for key in required if key not in raw]
        if missing:
            raise ValueError(f"{raw.get('name', 'team')}: missing {', '.join(missing)}")
        team = cls(**{key: raw[key] for key in required},
                   tempo_sd=raw.get("tempo_sd", 2.0))
        for key in ("tov_rate", "orb_rate", "three_rate", "three_pct",
                    "two_pct", "ft_pct"):
            value = getattr(team, key)
            if not 0 <= value <= 1:
                raise ValueError(f"{team.name}.{key} must be between 0 and 1")
        if team.ftr < 0 or team.tempo <= 0 or team.adj_off <= 0 or team.adj_def <= 0:
            raise ValueError(f"{team.name}: ftr must be nonnegative and ratings/tempo positive")
        if team.tempo_sd < 0:
            raise ValueError(f"{team.name}.tempo_sd must be nonnegative")
        return team


def expected_efficiency(offense: Team, defense: Team, national_avg: float) -> float:
    """Expected points per possession from additive adjusted-efficiency matchup."""
    return max(0.55, (offense.adj_off + national_avg - defense.adj_def) / 100.0)


def _poisson(lam: float, rng: random.Random) -> int:
    if lam <= 0:
        return 0
    # Knuth sampler; FTA rates are small for a single field-goal attempt.
    limit = math.exp(-lam)
    product = 1.0
    count = 0
    while product > limit:
        count += 1
        product *= rng.random()
    return count - 1


def _raw_possession_points(team: Team, rng: random.Random) -> int:
    if rng.random() < team.tov_rate:
        return 0
    points = 0
    # Offensive rebounds can extend a possession. Cap retries to keep the
    # finite-state approximation stable; the cap is rare at realistic rates.
    for _ in range(4):
        is_three = rng.random() < team.three_rate
        made = rng.random() < (team.three_pct if is_three else team.two_pct)
        if made:
            points += 3 if is_three else 2
        attempts = _poisson(team.ftr, rng)
        points += sum(1 for _ in range(attempts) if rng.random() < team.ft_pct)
        if made or rng.random() >= team.orb_rate:
            break
    return points


def _calibrated_distribution(team: Team, target_ppp: float, samples: int,
                             rng: random.Random) -> tuple[list[int], list[float]]:
    counts = [0] * 13
    for _ in range(samples):
        points = min(12, _raw_possession_points(team, rng))
        counts[points] += 1
    raw_probs = [count / samples for count in counts]
    # Exponential tilting matches the adjusted-efficiency mean while preserving
    # the event-derived shape. This avoids an arbitrary points multiplier.
    def tilted_mean(lam: float) -> float:
        weights = [p * math.exp(max(-40, min(40, lam * x)))
                   for x, p in enumerate(raw_probs)]
        total = sum(weights)
        return sum(x * w for x, w in enumerate(weights)) / total if total else 0.0
    low, high = -8.0, 8.0
    for _ in range(80):
        mid = (low + high) / 2
        if tilted_mean(mid) < target_ppp:
            low = mid
        else:
            high = mid
    lam = (low + high) / 2
    weights = [p * math.exp(max(-40, min(40, lam * x)))
               for x, p in enumerate(raw_probs)]
    total = sum(weights)
    probs = [w / total for w in weights]
    return list(range(len(probs))), probs


def _draw_points(values: list[int], probs: list[float], rng: random.Random) -> int:
    r = rng.random()
    cumulative = 0.0
    for value, probability in zip(values, probs):
        cumulative += probability
        if r <= cumulative:
            return value
    return values[-1]


def american_odds_ev(prob_win: float, prob_loss: float, odds: int) -> dict[str, float]:
    if odds == 0:
        raise ValueError("American odds cannot be zero")
    # Normalize to one unit risked. A win returns 100/|odds| profit at
    # negative odds, or odds/100 profit at positive odds; a loss costs one.
    net_win = 100 / abs(odds) if odds < 0 else odds / 100
    return {"break_even_probability": 1 / (1 + net_win),
            "ev_per_unit_risked": prob_win * net_win - prob_loss}


def simulate_game(game: dict[str, Any], simulations: int = 50000,
                  seed: int = 20261209, national_avg: float = 105.0,
                  event_samples: int = 30000) -> dict[str, Any]:
    if simulations < 1000:
        raise ValueError("Use at least 1,000 simulations")
    if event_samples < 1000:
        raise ValueError("Use at least 1,000 event samples per team")
    home = Team.from_dict(game["home"])
    away = Team.from_dict(game["away"])
    rng = random.Random(seed)
    expected_possessions = (home.tempo + away.tempo) / 2
    home_ppp = expected_efficiency(home, away, national_avg)
    away_ppp = expected_efficiency(away, home, national_avg)
    home_values, home_probs = _calibrated_distribution(home, home_ppp, event_samples, rng)
    away_values, away_probs = _calibrated_distribution(away, away_ppp, event_samples, rng)

    totals: list[int] = []
    home_scores: list[int] = []
    away_scores: list[int] = []
    for _ in range(simulations):
        possessions = max(45, min(90, round(rng.gauss(expected_possessions,
                                                       (home.tempo_sd + away.tempo_sd) / 2))))
        h = sum(_draw_points(home_values, home_probs, rng) for _ in range(possessions))
        a = sum(_draw_points(away_values, away_probs, rng) for _ in range(possessions))
        home_scores.append(h)
        away_scores.append(a)
        totals.append(h + a)

    market = game.get("market", {})
    result: dict[str, Any] = {
        "model_version": "samstradamus-totals-mc-0.1.0",
        "status": "prototype_unvalidated",
        "game": f"{home.name} vs {away.name}",
        "simulations": simulations,
        "seed": seed,
        "expected_possessions": round(expected_possessions, 2),
        "projected_score": {
            home.name: round(sum(home_scores) / simulations, 2),
            away.name: round(sum(away_scores) / simulations, 2),
        },
        "projected_total_mean": round(sum(totals) / simulations, 2),
        "projected_total_median": sorted(totals)[simulations // 2],
        "total_sd": round((sum((x - sum(totals) / simulations) ** 2
                               for x in totals) / simulations) ** 0.5, 2),
        "prediction_interval_90": {
            "low": sorted(totals)[int(simulations * 0.05)],
            "high": sorted(totals)[min(simulations - 1, int(simulations * 0.95))],
        },
        "inputs_warning": "All team inputs must be sourced from pregame snapshots; no data or injury feed is connected.",
    }
    if "total" in market:
        line = float(market["total"])
        over = sum(x > line for x in totals) / simulations
        under = sum(x < line for x in totals) / simulations
        push = 1 - over - under
        market_result: dict[str, Any] = {
            "line": line,
            "prob_over": round(over, 5),
            "prob_under": round(under, 5),
            "prob_push": round(push, 5),
        }
        if "over_odds" in market:
            ev = american_odds_ev(over, under, int(market["over_odds"]))
            market_result["over_price"] = {**ev}
        if "under_odds" in market:
            ev = american_odds_ev(under, over, int(market["under_odds"]))
            market_result["under_price"] = {**ev}
        result["market_comparison"] = market_result
    return result


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Samstradamus experimental totals Monte Carlo")
    parser.add_argument("input", type=Path, help="JSON matchup input")
    parser.add_argument("--simulations", type=int, default=50000)
    parser.add_argument("--seed", type=int, default=20261209)
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    print(json.dumps(simulate_game(payload, simulations=args.simulations, seed=args.seed),
                     indent=2))


if __name__ == "__main__":
    main()
