"""
Strategy generation, evaluation and optimisation.

The key structural insight
--------------------------
In the deterministic lap-time model, total race time decomposes as

    T = SUM_laps [ base_pace + fuel_effect * fuel(lap) - evolution(lap) ]
      + SUM_stints SUM_age tyre_delta(compound, age)
      + n_stops * pit_loss

The first sum depends only on lap *number*, and every strategy runs the same
number of laps -- so it is identical for every strategy and cancels out of any
comparison. The tyre term depends only on (compound, age within stint), never
on which lap of the race it happens to be.

That means the strategy problem separates exactly:

    minimise  J = SUM_stints stint_cost(compound_i, length_i) + n_stops * pit_loss
    subject to SUM_i length_i = race_laps,  min_stint <= length_i <= max_stint

`stint_cost` is precomputable as a lookup table, and the constrained partition
is solved exactly by dynamic programming (a min-plus convolution over stint
lengths) rather than by sampling candidate stop laps. The optimum returned here
is the true optimum of the deterministic model, not a search heuristic.

Stochastic effects -- safety cars, pit stop variance, traffic, reliability --
break the decomposition, which is exactly why the Monte Carlo engine exists.
The workflow is: enumerate and rank with this exact deterministic optimiser,
then re-rank the shortlist under uncertainty with the ensemble.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np

from ..models.parameters import DRY_COMPOUNDS
from ..simulation.monte_carlo import StrategyPlan
from ..simulation.race_model import RaceModel

INF = float("inf")


@dataclass
class StintPlan:
    compound: str
    start_lap: int
    end_lap: int
    laps: int
    tyre_cost_s: float
    end_grip_fraction: float
    end_condition: str

    def as_dict(self) -> dict:
        return {
            "compound": self.compound,
            "start_lap": self.start_lap,
            "end_lap": self.end_lap,
            "laps": self.laps,
            "tyre_cost_s": round(self.tyre_cost_s, 3),
            "end_grip_fraction": round(self.end_grip_fraction, 4),
            "end_condition": self.end_condition,
        }


@dataclass
class EvaluatedStrategy:
    """One fully costed strategy."""

    strategy_id: str
    label: str
    compounds: list[str]
    stints: list[StintPlan]
    stop_laps: list[int]
    n_stops: int
    tyre_cost_s: float
    pit_cost_s: float
    relative_cost_s: float  # tyre + pit; comparable across strategies
    expected_race_time_s: float  # full modelled race time, deterministic
    best_case_s: float
    worst_case_s: float
    risk_index: float  # 0-1
    max_stint_grip_loss: float
    feasible: bool
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "strategy_id": self.strategy_id,
            "label": self.label,
            "compounds": self.compounds,
            "stints": [s.as_dict() for s in self.stints],
            "stop_laps": self.stop_laps,
            "n_stops": self.n_stops,
            "tyre_cost_s": round(self.tyre_cost_s, 3),
            "pit_cost_s": round(self.pit_cost_s, 3),
            "relative_cost_s": round(self.relative_cost_s, 3),
            "expected_race_time_s": round(self.expected_race_time_s, 3),
            "best_case_s": round(self.best_case_s, 3),
            "worst_case_s": round(self.worst_case_s, 3),
            "risk_index": round(self.risk_index, 3),
            "max_stint_grip_loss": round(self.max_stint_grip_loss, 4),
            "feasible": self.feasible,
            "notes": self.notes,
        }

    def to_plan(self, driver_id: str, stop_window_laps: int = 3) -> StrategyPlan:
        return StrategyPlan(
            driver_id=driver_id,
            starting_compound=self.compounds[0],
            stops=[
                (lap, compound)
                for lap, compound in zip(self.stop_laps, self.compounds[1:])
            ],
            stop_window_laps=stop_window_laps,
        )


@dataclass
class StrategyConstraints:
    """User-controllable bounds on the strategy search."""

    min_stops: int = 1
    max_stops: int = 2
    min_stint_laps: int = 6
    max_stint_laps: int = 45
    allowed_compounds: tuple[str, ...] = DRY_COMPOUNDS
    starting_compound: str | None = None
    require_two_compounds: bool = True
    pit_loss_s: float | None = None


class StrategyEngine:
    """Generates, costs and ranks tyre strategies for one driver."""

    def __init__(self, model: RaceModel, driver_id: str) -> None:
        self.model = model
        self.driver_id = driver_id
        self.race_laps = model.race_laps
        self._stint_cost_cache: dict[str, np.ndarray] = {}
        self._grip_cache: dict[str, np.ndarray] = {}

    # -- cost tables --------------------------------------------------------

    def stint_cost_table(self, compound: str) -> np.ndarray:
        """
        Cumulative tyre cost of a stint, indexed by stint length.

        `table[L]` is the total lap time lost to compound offset and
        degradation over a stint of L laps -- i.e. the sum of the per-lap tyre
        delta for ages 0 .. L-1. Precomputed once per compound so the dynamic
        program below is pure table lookup.
        """
        cached = self._stint_cost_cache.get(compound)
        if cached is not None:
            return cached

        max_len = self.race_laps + 1
        ages = np.arange(max_len, dtype=float)
        tyre = self.model.tyre_model(compound, self.driver_id)
        mid_fuel = self.model.starting_fuel_kg * 0.5
        per_lap = tyre.lap_time_delta_s(ages, self.model.grip_sensitivity_s, mid_fuel)
        table = np.concatenate(([0.0], np.cumsum(per_lap)[:-1]))

        self._stint_cost_cache[compound] = table
        self._grip_cache[compound] = np.asarray(
            tyre.grip_fraction(ages, mid_fuel), dtype=float
        )
        return table

    def grip_table(self, compound: str) -> np.ndarray:
        if compound not in self._grip_cache:
            self.stint_cost_table(compound)
        return self._grip_cache[compound]

    # -- exact stint-length optimisation ------------------------------------

    def _optimal_split(
        self, compounds: list[str], constraints: StrategyConstraints
    ) -> tuple[list[int], float]:
        """
        Exact minimum-cost partition of the race into stints of the given
        compounds, by dynamic programming.

        State: f[i][n] = minimum tyre cost of covering the first n laps with
        the first i stints. Transition:

            f[i][n] = min over L in [min_stint, max_stint] of
                      f[i-1][n-L] + stint_cost(compound_i, L)

        Complexity O(k * N * L). With k <= 3 stints, N <= 78 laps and
        L <= 45 that is a few thousand operations -- exact and instant.
        """
        k = len(compounds)
        n_laps = self.race_laps
        lo = max(1, constraints.min_stint_laps)
        hi = min(constraints.max_stint_laps, n_laps)

        f = np.full((k + 1, n_laps + 1), INF)
        choice = np.full((k + 1, n_laps + 1), -1, dtype=int)
        f[0, 0] = 0.0

        for i in range(1, k + 1):
            table = self.stint_cost_table(compounds[i - 1])
            for n in range(1, n_laps + 1):
                best, best_len = INF, -1
                upper = min(hi, n)
                for length in range(lo, upper + 1):
                    prev = f[i - 1, n - length]
                    if prev == INF:
                        continue
                    total = prev + table[length]
                    if total < best:
                        best, best_len = total, length
                f[i, n] = best
                choice[i, n] = best_len

        if f[k, n_laps] == INF:
            return [], INF

        lengths: list[int] = []
        n = n_laps
        for i in range(k, 0, -1):
            length = int(choice[i, n])
            lengths.append(length)
            n -= length
        lengths.reverse()
        return lengths, float(f[k, n_laps])

    # -- generation ---------------------------------------------------------

    def generate(self, constraints: StrategyConstraints | None = None) -> list[EvaluatedStrategy]:
        """
        Enumerate every compound sequence permitted by the constraints, solve
        each one's optimal stint split exactly, and return them ranked.
        """
        c = constraints or StrategyConstraints()
        pit_loss = (
            c.pit_loss_s if c.pit_loss_s is not None else self.model.pit_loss_s
        ) + self.model.pace[self.driver_id].pit_crew_mean_s

        strategies: list[EvaluatedStrategy] = []
        seen: set[tuple[str, ...]] = set()

        for n_stops in range(c.min_stops, c.max_stops + 1):
            for sequence in itertools.product(c.allowed_compounds, repeat=n_stops + 1):
                if c.starting_compound and sequence[0] != c.starting_compound:
                    continue
                if c.require_two_compounds and len(set(sequence)) < 2:
                    continue
                # Consecutive identical compounds are legal but never optimal:
                # the same stint split on one set is always cheaper by a pit
                # stop. Skip them to keep the ranked list readable.
                if any(a == b for a, b in zip(sequence, sequence[1:])):
                    continue
                if sequence in seen:
                    continue
                seen.add(sequence)

                evaluated = self.evaluate(list(sequence), constraints=c, pit_loss=pit_loss)
                if evaluated.feasible:
                    strategies.append(evaluated)

        strategies.sort(key=lambda s: s.relative_cost_s)
        return strategies

    # -- evaluation ---------------------------------------------------------

    def evaluate(
        self,
        compounds: list[str],
        *,
        constraints: StrategyConstraints | None = None,
        stop_laps: list[int] | None = None,
        pit_loss: float | None = None,
    ) -> EvaluatedStrategy:
        """
        Cost a specific compound sequence.

        If `stop_laps` is supplied the split is taken as given (used by the
        what-if view, where the user pins the stops); otherwise the optimal
        split is solved.
        """
        c = constraints or StrategyConstraints()
        if pit_loss is None:
            pit_loss = self.model.pit_loss_s + self.model.pace[self.driver_id].pit_crew_mean_s

        n_stops = len(compounds) - 1

        if stop_laps is not None:
            boundaries = [0, *sorted(stop_laps), self.race_laps]
            lengths = [boundaries[i + 1] - boundaries[i] for i in range(len(compounds))]
            tyre_cost = 0.0
            for compound, length in zip(compounds, lengths):
                if length <= 0:
                    return self._infeasible(compounds, "Stop laps produce an empty stint")
                tyre_cost += float(self.stint_cost_table(compound)[min(length, self.race_laps)])
        else:
            lengths, tyre_cost = self._optimal_split(compounds, c)
            if not lengths:
                return self._infeasible(
                    compounds,
                    f"No split of {self.race_laps} laps satisfies the stint bounds "
                    f"({c.min_stint_laps}-{c.max_stint_laps} laps)",
                )

        stints: list[StintPlan] = []
        cursor = 1
        computed_stop_laps: list[int] = []
        max_grip_loss = 0.0

        for compound, length in zip(compounds, lengths):
            grip = self.grip_table(compound)
            end_grip = float(grip[min(length, grip.size - 1)])
            max_grip_loss = max(max_grip_loss, 1.0 - end_grip)
            tyre = self.model.tyre_model(compound, self.driver_id)
            state = tyre.state(length, self.model.starting_fuel_kg * 0.5)
            stints.append(
                StintPlan(
                    compound=compound,
                    start_lap=cursor,
                    end_lap=cursor + length - 1,
                    laps=length,
                    tyre_cost_s=float(self.stint_cost_table(compound)[min(length, self.race_laps)]),
                    end_grip_fraction=end_grip,
                    end_condition=state.condition,
                )
            )
            cursor += length
            if cursor <= self.race_laps:
                computed_stop_laps.append(cursor - 1)

        pit_cost = n_stops * pit_loss
        relative = tyre_cost + pit_cost

        # Full modelled race time: add back the strategy-independent term so the
        # number shown to the user is an actual race time, not just a delta.
        baseline = sum(
            self.model.pace[self.driver_id].base_lap_time_s
            + self.model.fuel_effect_s_per_kg * self.model.fuel_mass_at_lap(lap)
            - self.model.track_evolution_s(lap)
            for lap in range(1, self.race_laps + 1)
        )
        expected = baseline + relative

        risk, notes = self._assess_risk(compounds, lengths, n_stops)
        # Best/worst case bound the pit stop and consistency variance over the
        # race: n stops of pit sigma plus race_laps of lap-time sigma, combined
        # in quadrature since they are independent.
        pace = self.model.pace[self.driver_id]
        sigma_total = float(
            np.sqrt(
                n_stops * pace.pit_crew_sigma_s**2
                + self.race_laps * pace.consistency_sigma_s**2
            )
        )

        return EvaluatedStrategy(
            strategy_id="-".join(c[0] for c in compounds) + f"-{n_stops}s",
            label=" → ".join(c[0] for c in compounds),
            compounds=list(compounds),
            stints=stints,
            stop_laps=computed_stop_laps,
            n_stops=n_stops,
            tyre_cost_s=tyre_cost,
            pit_cost_s=pit_cost,
            relative_cost_s=relative,
            expected_race_time_s=expected,
            best_case_s=expected - 1.96 * sigma_total,
            worst_case_s=expected + 1.96 * sigma_total + risk * 12.0,
            risk_index=risk,
            max_stint_grip_loss=max_grip_loss,
            feasible=True,
            notes=notes,
        )

    def _infeasible(self, compounds: list[str], reason: str) -> EvaluatedStrategy:
        return EvaluatedStrategy(
            strategy_id="-".join(c[0] for c in compounds),
            label=" → ".join(c[0] for c in compounds),
            compounds=list(compounds),
            stints=[],
            stop_laps=[],
            n_stops=max(0, len(compounds) - 1),
            tyre_cost_s=INF,
            pit_cost_s=INF,
            relative_cost_s=INF,
            expected_race_time_s=INF,
            best_case_s=INF,
            worst_case_s=INF,
            risk_index=1.0,
            max_stint_grip_loss=1.0,
            feasible=False,
            notes=[reason],
        )

    def _assess_risk(
        self, compounds: list[str], lengths: list[int], n_stops: int
    ) -> tuple[float, list[str]]:
        """
        Risk index for a strategy, 0 (robust) to 1 (fragile).

        Three contributions, each with a stated reason so the UI can explain
        the number rather than just display it:

          * cliff exposure -- how far each stint runs past the compound's
            cliff onset, where the model is least trustworthy and a real tyre
            is most likely to fall away
          * stop count -- every stop is an opportunity for a slow stop and an
            exposure to losing track position
          * safety car exposure -- a strategy with few stops loses more when a
            safety car hands cheap stops to everyone else
        """
        notes: list[str] = []
        cliff_exposure = 0.0

        for compound, length in zip(compounds, lengths):
            params = self.model.tyre_model(compound, self.driver_id).compound
            over = length - params.cliff_onset_laps
            if over > 0:
                cliff_exposure = max(cliff_exposure, over / max(1.0, params.cliff_onset_laps))
                notes.append(
                    f"{params.label} stint of {length} laps runs "
                    f"{over:.0f} laps past the modelled cliff onset"
                )

        stop_risk = min(1.0, n_stops / 3.0) * 0.35
        sc_probability = self.model.circuit.definition.safety_car_probability
        sc_exposure = sc_probability * (0.45 if n_stops <= 1 else 0.20)
        if n_stops <= 1 and sc_probability > 0.4:
            notes.append(
                f"One-stop with a {sc_probability:.0%} safety car rate: a mid-race "
                f"deployment would give rivals a cheap stop this plan cannot answer"
            )

        risk = float(np.clip(0.55 * min(1.0, cliff_exposure) + stop_risk + sc_exposure, 0.0, 1.0))
        return risk, notes


# --------------------------------------------------------------------------
# What-if analysis
# --------------------------------------------------------------------------


@dataclass
class WhatIfScenario:
    """A parameter perturbation applied to the baseline model."""

    name: str
    tyre_degradation_scale: float = 1.0
    pit_loss_delta_s: float = 0.0
    safety_car_probability_delta: float = 0.0
    track_temp_delta_c: float = 0.0
    driver_pace_delta_s: float = 0.0

    def describe(self) -> list[str]:
        parts: list[str] = []
        if self.tyre_degradation_scale != 1.0:
            parts.append(f"Tyre degradation ×{self.tyre_degradation_scale:.2f}")
        if self.pit_loss_delta_s:
            parts.append(f"Pit loss {self.pit_loss_delta_s:+.1f}s")
        if self.safety_car_probability_delta:
            parts.append(
                f"Safety car probability {self.safety_car_probability_delta:+.0%}"
            )
        if self.track_temp_delta_c:
            parts.append(f"Track temperature {self.track_temp_delta_c:+.0f}°C")
        if self.driver_pace_delta_s:
            parts.append(f"Driver pace {self.driver_pace_delta_s:+.2f}s/lap")
        return parts or ["Baseline"]
