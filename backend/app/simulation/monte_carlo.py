"""
Vectorised Monte Carlo race simulation.

Running ten thousand races lap by lap in a Python loop is roughly 10^7 inner
iterations and takes minutes. Running them as array operations over a
(n_simulations, n_drivers) state matrix -- looping only over laps -- is about
50 iterations of 200k-element NumPy work and takes well under a second.

That restructuring is the whole point of this module. The physics is identical
to `race_engine`; what changes is that the simulation index becomes an array
axis instead of an outer loop.

    state[s, d]  =  the state of driver d in simulation s

Every stochastic input is drawn as a full (n_simulations, n_drivers) array in
one call, which is both far faster than per-sample draws and reproducible: a
given seed produces the same array regardless of how the work is chunked.

Where this engine simplifies relative to the single-race engine
---------------------------------------------------------------
* Overtaking is resolved by odd-even transposition rather than a full
  sequential sweep. A car can therefore advance at most one position per lap.
  The single-race engine has the same practical limit, so the two agree.
* Pit stops are drawn once per simulation up front rather than being decided
  reactively, so this engine cannot model a driver reacting to a safety car by
  pitting. Safety car *timing* is still modelled, and its effect on gaps is
  applied; only the opportunistic stop is missing. This is the single largest
  known bias in the ensemble and is documented in docs/simulation-model.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..models.parameters import DRY_COMPOUNDS
from .race_engine import SAFETY_CAR_COOLDOWN_LAPS
from .race_model import RaceModel

MAX_TYRE_AGE = 90  # lookup table bound; longer stints clamp to the last entry


@dataclass
class StrategyPlan:
    """A tyre plan for one driver: starting compound plus scheduled stops."""

    driver_id: str
    starting_compound: str
    stops: list[tuple[int, str]] = field(default_factory=list)  # (lap, compound)
    stop_window_laps: int = 3  # +/- jitter applied per simulation

    @property
    def n_stops(self) -> int:
        return len(self.stops)

    @property
    def compound_sequence(self) -> list[str]:
        return [self.starting_compound] + [c for _, c in self.stops]

    @property
    def label(self) -> str:
        return " → ".join(c[0] for c in self.compound_sequence)


@dataclass
class MonteCarloResult:
    """Aggregated outcome of an ensemble."""

    n_simulations: int
    circuit_id: str
    race_laps: int
    seed: int
    driver_ids: list[str]
    win_probability: dict[str, float]
    podium_probability: dict[str, float]
    top5_probability: dict[str, float]
    top10_probability: dict[str, float]
    points_probability: dict[str, float]
    expected_position: dict[str, float]
    position_std: dict[str, float]
    median_position: dict[str, int]
    expected_race_time_s: dict[str, float]
    race_time_p10_s: dict[str, float]
    race_time_p90_s: dict[str, float]
    dnf_probability: dict[str, float]
    position_distribution: dict[str, list[float]]  # index 0 = P1
    finishing_positions: np.ndarray  # (S, D) raw, for downstream analysis
    finished: np.ndarray  # (S, D) bool, False where the car retired
    safety_car_rate: float
    mean_safety_car_laps: float
    model_summary: dict

    def as_dict(self, include_raw: bool = False) -> dict:
        payload = {
            "n_simulations": self.n_simulations,
            "circuit_id": self.circuit_id,
            "race_laps": self.race_laps,
            "seed": self.seed,
            "driver_ids": self.driver_ids,
            "win_probability": self.win_probability,
            "podium_probability": self.podium_probability,
            "top5_probability": self.top5_probability,
            "top10_probability": self.top10_probability,
            "points_probability": self.points_probability,
            "expected_position": self.expected_position,
            "position_std": self.position_std,
            "median_position": self.median_position,
            "expected_race_time_s": self.expected_race_time_s,
            "race_time_p10_s": self.race_time_p10_s,
            "race_time_p90_s": self.race_time_p90_s,
            "dnf_probability": self.dnf_probability,
            "position_distribution": self.position_distribution,
            "safety_car_rate": self.safety_car_rate,
            "mean_safety_car_laps": self.mean_safety_car_laps,
            "model_summary": self.model_summary,
        }
        if include_raw:
            payload["finishing_positions"] = self.finishing_positions.tolist()
        return payload


class MonteCarloEngine:
    """
    Ensemble race simulator.

    Construct with a `RaceModel` and one `StrategyPlan` per driver, then call
    `run`. Progress is reported through an optional callback so the API can
    stream a progress bar without blocking.
    """

    def __init__(
        self,
        model: RaceModel,
        plans: list[StrategyPlan],
        *,
        seed: int = 0,
        safety_car_probability: float | None = None,
        enable_reliability: bool = True,
    ) -> None:
        self.model = model
        self.plans = plans
        self.driver_ids = [p.driver_id for p in plans]
        self.seed = int(seed)
        self.enable_reliability = enable_reliability
        self.safety_car_probability = (
            safety_car_probability
            if safety_car_probability is not None
            else model.circuit.definition.safety_car_probability
        )
        self.n_drivers = len(plans)
        self.compounds = list(DRY_COMPOUNDS) if not model.conditions.is_wet else [
            "INTERMEDIATE",
            "WET",
        ]
        self._compound_index = {c: i for i, c in enumerate(self.compounds)}
        self._tyre_table = self._build_tyre_table()

    # -- precomputation -----------------------------------------------------

    def _build_tyre_table(self) -> np.ndarray:
        """
        Precompute tyre lap-time deltas for every (driver, compound, age).

        Shape (D, C, MAX_TYRE_AGE + 1). Built once, then indexed with fancy
        indexing inside the lap loop -- which turns the most expensive part of
        the per-lap cost (evaluating an exponential and a quadratic per car)
        into a memory lookup.

        Fuel mass is held at the race's mid-point value for this table. The
        fuel-tyre coupling term is second-order compared with the direct fuel
        mass effect, which *is* modelled exactly per lap, so this approximation
        costs well under a hundredth of a second per lap.
        """
        mid_fuel = self.model.starting_fuel_kg * 0.5
        ages = np.arange(MAX_TYRE_AGE + 1, dtype=float)
        table = np.zeros((self.n_drivers, len(self.compounds), ages.size))
        for d, driver_id in enumerate(self.driver_ids):
            for c, compound in enumerate(self.compounds):
                tyre = self.model.tyre_model(compound, driver_id)
                table[d, c] = tyre.lap_time_delta_s(
                    ages, self.model.grip_sensitivity_s, mid_fuel
                )
        return table

    def _draw_stop_schedule(
        self, rng: np.random.Generator, n_sims: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """
        Draw per-simulation pit stop laps and target compounds.

        Returns:
            stop_laps      (S, D, max_stops) int, -1 where the plan has no stop
            stop_compounds (D, max_stops)    int compound index

        The lap is jittered uniformly within the plan's window so the ensemble
        explores the neighbourhood of the nominal strategy rather than assuming
        the team executes a pre-declared lap exactly.
        """
        max_stops = max(1, max((p.n_stops for p in self.plans), default=1))
        stop_laps = np.full((n_sims, self.n_drivers, max_stops), -1, dtype=np.int32)
        stop_compounds = np.zeros((self.n_drivers, max_stops), dtype=np.int32)

        for d, plan in enumerate(self.plans):
            for s_idx, (lap, compound) in enumerate(plan.stops):
                jitter = rng.integers(
                    -plan.stop_window_laps, plan.stop_window_laps + 1, size=n_sims
                )
                laps = np.clip(lap + jitter, 2, self.model.race_laps - 1)
                stop_laps[:, d, s_idx] = laps
                stop_compounds[d, s_idx] = self._compound_index.get(compound, 0)

        # Guarantee stops stay in ascending order after jitter.
        valid = stop_laps >= 0
        stop_laps_sorted = np.where(valid, stop_laps, np.iinfo(np.int32).max)
        stop_laps_sorted.sort(axis=2)
        stop_laps = np.where(
            stop_laps_sorted == np.iinfo(np.int32).max, -1, stop_laps_sorted
        )

        # Two stops can land on the same lap after jitter, and a car can only
        # make one of them, so the other would be lost along with every later
        # stop. Push clashes a lap later, then pull back any that ran past the
        # last lap a car may pit on.
        for k in range(1, max_stops):
            clash = (stop_laps[:, :, k] >= 0) & (stop_laps[:, :, k] <= stop_laps[:, :, k - 1])
            stop_laps[:, :, k] = np.where(clash, stop_laps[:, :, k - 1] + 1, stop_laps[:, :, k])
        latest = np.full((n_sims, self.n_drivers), self.model.race_laps - 1, dtype=np.int32)
        for k in range(max_stops - 1, -1, -1):
            planned = stop_laps[:, :, k] >= 0
            stop_laps[:, :, k] = np.where(
                planned, np.minimum(stop_laps[:, :, k], latest), stop_laps[:, :, k]
            )
            latest = np.where(planned, stop_laps[:, :, k] - 1, latest)
        return stop_laps, stop_compounds

    # -- main loop ----------------------------------------------------------

    def run(
        self,
        n_simulations: int,
        *,
        progress_callback=None,
        chunk_laps: int = 1,
        pace_offsets_s: np.ndarray | None = None,
        grid_slots: np.ndarray | None = None,
    ) -> MonteCarloResult:
        """
        Simulate the ensemble.

        `pace_offsets_s` (S, D) shifts each car's lap time in each simulation,
        and `grid_slots` (S, D) sets each starting position, counted from 0.
        Left out, every race has the same pace and the grid is the plan order.
        The season simulator uses both to vary form between races.
        """
        model = self.model
        D = self.n_drivers
        S = int(n_simulations)
        laps = model.race_laps
        rng = np.random.default_rng(self.seed)

        base_pace = np.array(
            [model.pace[d].base_lap_time_s for d in self.driver_ids], dtype=float
        )
        base_pace = np.broadcast_to(
            base_pace if pace_offsets_s is None else base_pace + pace_offsets_s, (S, D)
        )
        sigma = np.array(
            [model.pace[d].consistency_sigma_s for d in self.driver_ids], dtype=float
        )
        racecraft = np.array(
            [model.pace[d].racecraft for d in self.driver_ids], dtype=float
        )
        reliability = np.array(
            [model.pace[d].reliability for d in self.driver_ids], dtype=float
        )
        pit_mean = np.array(
            [model.pace[d].pit_crew_mean_s for d in self.driver_ids], dtype=float
        )
        pit_sigma = np.array(
            [model.pace[d].pit_crew_sigma_s for d in self.driver_ids], dtype=float
        )
        start_delta = np.array(
            [model.pace[d].start_delta_s for d in self.driver_ids], dtype=float
        )

        stop_laps, stop_compounds = self._draw_stop_schedule(rng, S)
        start_compound_idx = np.array(
            [self._compound_index.get(p.starting_compound, 0) for p in self.plans],
            dtype=np.int32,
        )

        # ---- state ---------------------------------------------------------
        cum_time = np.zeros((S, D), dtype=float)
        tyre_age = np.zeros((S, D), dtype=np.int32)
        compound = np.tile(start_compound_idx, (S, 1))
        alive = np.ones((S, D), dtype=bool)
        stops_done = np.zeros((S, D), dtype=np.int32)
        laps_completed = np.zeros((S, D), dtype=np.int32)

        # ---- race start ----------------------------------------------------
        p = model.params
        slots = np.arange(D) if grid_slots is None else grid_slots
        grid_penalty = np.broadcast_to(p.grid_position_time_penalty_s * slots, (S, D))
        start_draw = rng.normal(
            start_delta[None, :], p.start_performance_sigma_s, size=(S, D)
        )
        cum_time += np.maximum(0.0, grid_penalty + start_draw)

        # ---- safety car schedule ------------------------------------------
        # Hazard is spread over eligible laps only (neither the opening nor the
        # final lap can start a period), so the per-race rate reproduces the
        # circuit's published figure. Must match race_engine._per_lap_sc_hazard.
        sc_eligible_laps = max(1, laps - 2)
        sc_hazard = 1.0 - (1.0 - float(np.clip(self.safety_car_probability, 0, 0.95))) ** (
            1.0 / sc_eligible_laps
        )
        sc_active = np.zeros((S, laps + 1), dtype=bool)
        sc_remaining = np.zeros(S, dtype=np.int32)
        sc_cooldown = np.zeros(S, dtype=np.int32)
        sc_total_laps = np.zeros(S, dtype=np.int32)

        dnf_hazard = 1.0 - (
            1.0 - np.clip(p.base_dnf_probability_per_race * (2.0 - reliability), 0, 0.6)
        ) ** (1.0 / max(1, laps))

        fuel_effect = model.fuel_effect_s_per_kg
        driver_idx = np.arange(D)

        for lap in range(1, laps + 1):
            # -- safety car state machine (vectorised over simulations) ------
            # The cooldown mirrors the single-race engine: a period cannot
            # begin while a previous one is still clearing, which stops
            # neutralisations stacking to cover half a short race.
            newly_deployed = (
                (sc_remaining == 0)
                & (sc_cooldown == 0)
                & (rng.random(S) < sc_hazard)
                & (lap > 1)
                & (lap < laps)
            )
            duration = rng.integers(
                p.safety_car_min_laps, p.safety_car_max_laps + 1, size=S
            ).astype(np.int32)
            sc_remaining = np.where(newly_deployed, duration, sc_remaining)
            sc_cooldown = np.where(
                newly_deployed, duration + SAFETY_CAR_COOLDOWN_LAPS, sc_cooldown
            )
            sc_total_laps += np.where(newly_deployed, duration, 0)
            under_sc = sc_remaining > 0
            sc_active[:, lap] = under_sc

            # -- clean lap time ---------------------------------------------
            fuel = model.fuel_mass_at_lap(lap)
            evolution = model.track_evolution_s(lap)
            age_idx = np.clip(tyre_age, 0, MAX_TYRE_AGE)
            tyre_delta = self._tyre_table[driver_idx[None, :], compound, age_idx]

            lap_time = base_pace + fuel_effect * fuel + tyre_delta - evolution

            # -- traffic ------------------------------------------------------
            order = np.argsort(cum_time, axis=1, kind="stable")
            sorted_time = np.take_along_axis(cum_time, order, axis=1)
            gaps_sorted = np.full((S, D), 999.0)
            gaps_sorted[:, 1:] = np.diff(sorted_time, axis=1)
            gaps = np.empty_like(gaps_sorted)
            np.put_along_axis(gaps, order, gaps_sorted, axis=1)

            closeness = np.clip(1.0 - gaps / p.dirty_air_threshold_s, 0.0, 1.0)
            dirty_air = p.dirty_air_max_loss_s * closeness**1.6
            drs_gain = np.where(
                (gaps <= p.drs_gap_threshold_s) & (lap > 2),
                p.drs_benefit_s
                * np.sqrt(np.clip(1.0 - gaps / p.drs_gap_threshold_s, 0.0, 1.0)),
                0.0,
            )
            lap_time += np.where(under_sc[:, None], 0.0, dirty_air - drs_gain)

            # -- driver noise -------------------------------------------------
            lap_time += rng.normal(0.0, 1.0, size=(S, D)) * sigma[None, :]

            # -- pit stops ----------------------------------------------------
            stop_idx = np.clip(stops_done, 0, stop_laps.shape[2] - 1)
            next_stop_lap = np.take_along_axis(
                stop_laps, stop_idx[:, :, None], axis=2
            )[:, :, 0]
            pitting = (next_stop_lap == lap) & alive

            stationary = np.maximum(
                p.stationary_time_floor_s,
                rng.normal(pit_mean[None, :], pit_sigma[None, :], size=(S, D)),
            )
            botched = rng.random((S, D)) < p.botched_stop_probability
            stationary = stationary + botched * p.botched_stop_extra_s
            transit = np.where(
                under_sc[:, None],
                model.pit_loss_s * p.safety_car_pit_loss_fraction,
                model.pit_loss_s,
            )
            lap_time += np.where(pitting, transit + stationary, 0.0)

            # -- safety car pace ----------------------------------------------
            sc_lap_time = (
                base_pace + fuel_effect * fuel + tyre_delta - evolution
            ) * p.safety_car_lap_time_multiplier
            lap_time = np.where(under_sc[:, None], sc_lap_time, lap_time)

            # -- retirements ---------------------------------------------------
            if self.enable_reliability and lap > 1:
                failed = (rng.random((S, D)) < dnf_hazard[None, :]) & alive
                alive &= ~failed
            else:
                rng.random((S, D))  # keep the random stream aligned

            # -- advance -------------------------------------------------------
            cum_time += np.where(alive, lap_time, 0.0)
            laps_completed += alive.astype(np.int32)

            new_compound = np.take_along_axis(
                np.tile(stop_compounds, (S, 1, 1)), stop_idx[:, :, None], axis=2
            )[:, :, 0]
            compound = np.where(pitting, new_compound, compound)
            tyre_age = np.where(pitting, 0, tyre_age + alive.astype(np.int32))
            stops_done += pitting.astype(np.int32)

            # -- safety car bunching -------------------------------------------
            if under_sc.any():
                # Running cars only. A retired car's clock stops, so counting it
                # would make it the "leader" and drag the field back to the
                # moment it retired.
                running_time = np.where(alive, cum_time, np.inf)
                order_sc = np.argsort(running_time, axis=1, kind="stable")
                ranks = np.empty_like(order_sc)
                np.put_along_axis(
                    ranks, order_sc, np.tile(np.arange(D), (S, 1)), axis=1
                )
                bunching = under_sc[:, None] & alive
                leader = running_time.min(axis=1, keepdims=True)
                target = np.where(bunching, leader + 1.1 * ranks, cum_time)
                cum_time = cum_time + 0.55 * (target - cum_time)

            # -- overtaking (odd-even transposition) ---------------------------
            self._resolve_overtakes(
                cum_time, base_pace, compound, tyre_age, alive, under_sc, racecraft, rng
            )

            sc_remaining = np.maximum(0, sc_remaining - 1)
            sc_cooldown = np.maximum(0, sc_cooldown - 1)

            if progress_callback is not None and (lap % max(1, chunk_laps) == 0 or lap == laps):
                progress_callback(lap / laps)

        # ---- aggregate -------------------------------------------------------
        # Retired cars sort behind every finisher: rank first on laps completed
        # (descending), then on elapsed time.
        sort_key = (-laps_completed).astype(np.float64) * 1e9 + cum_time
        order = np.argsort(sort_key, axis=1, kind="stable")
        positions = np.empty_like(order)
        np.put_along_axis(positions, order, np.tile(np.arange(1, D + 1), (S, 1)), axis=1)

        return self._aggregate(
            positions, cum_time, alive, sc_active, sc_total_laps, S
        )

    def _resolve_overtakes(
        self,
        cum_time: np.ndarray,
        base_pace: np.ndarray,
        compound: np.ndarray,
        tyre_age: np.ndarray,
        alive: np.ndarray,
        under_sc: np.ndarray,
        racecraft: np.ndarray,
        rng: np.random.Generator,
    ) -> None:
        """
        Resolve one lap of position battles in place.

        Odd-even transposition: pairs (0,1), (2,3), ... are evaluated together,
        then (1,2), (3,4), .... Because no car appears in two pairs of the same
        phase, every swap in a phase is independent and can be applied as a
        single vectorised update. Two phases per lap allow a car to gain at
        most one position, matching the single-race engine.
        """
        S, D = cum_time.shape
        p = self.model.params
        difficulty = self.model.circuit.definition.overtaking_difficulty
        driver_idx = np.arange(D)

        age_idx = np.clip(tyre_age, 0, MAX_TYRE_AGE)
        clean_pace = self._tyre_table[driver_idx[None, :], compound, age_idx] + base_pace

        for phase in (0, 1):
            order = np.argsort(cum_time, axis=1, kind="stable")
            sorted_time = np.take_along_axis(cum_time, order, axis=1)
            sorted_pace = np.take_along_axis(clean_pace, order, axis=1)
            sorted_alive = np.take_along_axis(alive, order, axis=1)
            sorted_craft = racecraft[order]

            i = np.arange(phase, D - 1, 2)
            if i.size == 0:
                continue

            gap = sorted_time[:, i + 1] - sorted_time[:, i]
            advantage = sorted_pace[:, i] - sorted_pace[:, i + 1]  # follower faster
            eligible = (
                (gap <= p.dirty_air_threshold_s)
                & (advantage > 0)
                & sorted_alive[:, i]
                & sorted_alive[:, i + 1]
                & ~under_sc[:, None]
            )

            x = p.base_overtake_sensitivity * sorted_craft[:, i + 1] * (
                advantage - p.overtake_pace_threshold_s
            )
            probability = (1.0 / (1.0 + np.exp(-3.2 * x))) * (1.0 - difficulty)
            success = eligible & (rng.random((S, i.size)) < probability)

            if not success.any():
                continue

            # Apply the swap in elapsed-time space, then scatter back to the
            # unsorted driver axis.
            new_sorted = sorted_time.copy()
            passer_time = sorted_time[:, i] - 0.35
            defender_time = sorted_time[:, i] + 0.15
            new_sorted[:, i + 1] = np.where(success, passer_time, sorted_time[:, i + 1])
            new_sorted[:, i] = np.where(success, defender_time, sorted_time[:, i])
            np.put_along_axis(cum_time, order, new_sorted, axis=1)

    def _aggregate(
        self,
        positions: np.ndarray,
        cum_time: np.ndarray,
        alive: np.ndarray,
        sc_active: np.ndarray,
        sc_total_laps: np.ndarray,
        n_sims: int,
    ) -> MonteCarloResult:
        D = self.n_drivers
        ids = self.driver_ids

        def per_driver(values: np.ndarray) -> dict[str, float]:
            return {ids[d]: float(values[d]) for d in range(D)}

        win = (positions == 1).mean(axis=0)
        podium = (positions <= 3).mean(axis=0)
        top5 = (positions <= 5).mean(axis=0)
        top10 = (positions <= min(10, D)).mean(axis=0)
        points = ((positions <= 10) & alive).mean(axis=0)  # a retired car scores nothing
        dnf = (~alive).mean(axis=0)

        finished_time = np.where(alive, cum_time, np.nan)
        with np.errstate(all="ignore"):
            mean_time = np.nanmean(finished_time, axis=0)
            p10 = np.nanpercentile(finished_time, 10, axis=0)
            p90 = np.nanpercentile(finished_time, 90, axis=0)
        mean_time = np.nan_to_num(mean_time)
        p10 = np.nan_to_num(p10)
        p90 = np.nan_to_num(p90)

        distribution: dict[str, list[float]] = {}
        for d in range(D):
            counts = np.bincount(positions[:, d], minlength=D + 1)[1:]
            distribution[ids[d]] = (counts / n_sims).tolist()

        return MonteCarloResult(
            n_simulations=n_sims,
            circuit_id=self.model.circuit.id,
            race_laps=self.model.race_laps,
            seed=self.seed,
            driver_ids=ids,
            win_probability=per_driver(win),
            podium_probability=per_driver(podium),
            top5_probability=per_driver(top5),
            top10_probability=per_driver(top10),
            points_probability=per_driver(points),
            expected_position=per_driver(positions.mean(axis=0)),
            position_std=per_driver(positions.std(axis=0)),
            median_position={ids[d]: int(np.median(positions[:, d])) for d in range(D)},
            expected_race_time_s=per_driver(mean_time),
            race_time_p10_s=per_driver(p10),
            race_time_p90_s=per_driver(p90),
            dnf_probability=per_driver(dnf),
            position_distribution=distribution,
            finishing_positions=positions,
            finished=alive,
            safety_car_rate=float((sc_total_laps > 0).mean()),
            mean_safety_car_laps=float(sc_total_laps.mean()),
            model_summary=self.model.summary(),
        )
