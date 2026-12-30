"""
Championship simulation.

Runs the Monte Carlo race engine once per round, keeping seasons separate, so
simulation `s` of every round belongs to the same season and points can be added
up along it.

Racing the same ten cars with the same pace every weekend would make the title a
formality, and overstate how much the model knows. So each season draws how far
form departs from the baseline:

    team, all season     a car that turns out better or worse than expected
    driver, all season   the same for the person driving it
    weekend              set-up, track fit and everything else that varies

These sizes are estimates, not measurements. `uncertainty` scales all three so
their influence can be seen instead of taken on trust.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from ..data.entrants import DRIVERS, TEAMS
from .monte_carlo import MonteCarloEngine, StrategyPlan
from .race_engine import default_stop_lap
from .race_model import RaceModel

POINTS = np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1])

TEAM_SEASON_SIGMA_S = 0.25
DRIVER_SEASON_SIGMA_S = 0.10
WEEKEND_SIGMA_S = 0.20


def _standings(points: np.ndarray, wins: np.ndarray, seconds: np.ndarray) -> np.ndarray:
    """Championship positions, 1 = champion. Ties go to wins, then second places."""
    order = np.argsort(-(points + wins * 1e-3 + seconds * 1e-6), axis=1, kind="stable")
    ranks = np.empty_like(order)
    np.put_along_axis(
        ranks, order, np.broadcast_to(np.arange(1, points.shape[1] + 1), order.shape), axis=1
    )
    return ranks


def _summary(points: np.ndarray, wins: np.ndarray, ranks: np.ndarray, i: int) -> dict:
    p10, p90 = np.percentile(points[:, i], [10, 90])
    return {
        "title_probability": float((ranks[:, i] == 1).mean()),
        "expected_points": round(float(points[:, i].mean()), 1),
        "points_p10": float(p10),
        "points_p90": float(p90),
        "expected_wins": round(float(wins[:, i].mean()), 2),
        "position_distribution": [
            float((ranks[:, i] == rank).mean()) for rank in range(1, points.shape[1] + 1)
        ],
    }


def simulate_season(
    calendar: list[str],
    *,
    n_seasons: int = 2000,
    seed: int = 0,
    uncertainty: float = 1.0,
    on_round: Callable[[int], None] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """Simulate `n_seasons` championships over `calendar`, a list of circuit ids."""
    drivers = [d.id for d in DRIVERS]
    teams = [t.id for t in TEAMS]
    team_of = np.array([teams.index(d.team_id) for d in DRIVERS])
    shape = (n_seasons, len(drivers))

    rng = np.random.default_rng([seed, 1])
    season_form = uncertainty * (
        rng.normal(0.0, TEAM_SEASON_SIGMA_S, (n_seasons, len(teams)))[:, team_of]
        + rng.normal(0.0, DRIVER_SEASON_SIGMA_S, shape)
    )

    points = np.zeros((*shape, len(calendar)))
    wins = np.zeros(shape)
    seconds = np.zeros(shape)
    rounds = []

    for r, circuit_id in enumerate(calendar):
        if cancelled():
            return {}
        model = RaceModel(circuit_id, drivers)
        form = season_form + uncertainty * rng.normal(0.0, WEEKEND_SIGMA_S, shape)
        # Qualifying: the grid is that weekend's pace order.
        pace = np.array([model.pace[d].base_lap_time_s for d in drivers]) + form
        grid = np.argsort(np.argsort(pace, axis=1), axis=1)
        engine = MonteCarloEngine(
            model,
            [
                StrategyPlan(d, "MEDIUM", [(default_stop_lap(model.race_laps, i), "HARD")])
                for i, d in enumerate(drivers)
            ],
            seed=int(rng.integers(2**31)),
        )
        result = engine.run(n_seasons, pace_offsets_s=form, grid_slots=grid)
        places = result.finishing_positions
        scoring = (places <= len(POINTS)) & result.finished
        points[:, :, r] = np.where(scoring, POINTS[np.minimum(places, len(POINTS)) - 1], 0)
        won = (places == 1) & result.finished
        wins += won
        seconds += (places == 2) & result.finished
        rounds.append(
            {
                "circuit_id": circuit_id,
                "circuit_name": model.circuit.definition.short_name,
                "win_probability": dict(zip(drivers, won.mean(axis=0).tolist(), strict=True)),
            }
        )
        if on_round:
            on_round(r + 1)

    total = points.sum(axis=2)
    ranks = _standings(total, wins, seconds)
    running = points.cumsum(axis=2)

    # Decided once the leader is further ahead than one car can still score.
    top_two = np.sort(running, axis=1)[:, -2:, :]
    lead = top_two[:, 1] - top_two[:, 0]
    still_available = POINTS[0] * np.arange(len(calendar) - 1, -1, -1)
    for r, row in enumerate(rounds):
        row["decided_probability"] = (
            float((lead[:, r] > still_available[r]).mean()) if r < len(calendar) - 1 else 1.0
        )
        row["expected_points"] = dict(
            zip(drivers, running[:, :, r].mean(axis=0).round(1).tolist(), strict=True)
        )

    team_points = np.stack([total[:, team_of == t].sum(axis=1) for t in range(len(teams))], axis=1)
    team_wins = np.stack([wins[:, team_of == t].sum(axis=1) for t in range(len(teams))], axis=1)
    team_seconds = np.stack(
        [seconds[:, team_of == t].sum(axis=1) for t in range(len(teams))], axis=1
    )
    team_ranks = _standings(team_points, team_wins, team_seconds)

    closest = int(np.argmin(lead[:, -1]))
    champion, runner_up = np.argsort(ranks[closest])[:2]
    return {
        "n_seasons": n_seasons,
        "seed": seed,
        "uncertainty": uncertainty,
        "calendar": calendar,
        "drivers": {d: _summary(total, wins, ranks, i) for i, d in enumerate(drivers)},
        "teams": {t: _summary(team_points, team_wins, team_ranks, i) for i, t in enumerate(teams)},
        "rounds": rounds,
        "final_round_deciders": 1.0 - rounds[-2]["decided_probability"] if len(rounds) > 1 else 1.0,
        "average_margin": round(float(lead[:, -1].mean()), 1),
        "closest_season": {
            "champion_id": drivers[champion],
            "runner_up_id": drivers[runner_up],
            "margin": float(lead[closest, -1]),
            "champion_points": running[closest, champion].tolist(),
            "runner_up_points": running[closest, runner_up].tolist(),
        },
    }
