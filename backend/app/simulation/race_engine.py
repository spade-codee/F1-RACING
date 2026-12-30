"""
Single-race simulation engine.

Simulates one race lap by lap, recording every state transition so the result
can be replayed, inspected and explained. This is the engine behind the race
view, the replay and the AI Race Engineer's factual context.

Determinism
-----------
Given a fixed seed the output is bit-for-bit reproducible. Each source of luck
(starts, lap noise and failures, safety cars, overtakes, each car's pit crew)
has its own generator derived from the seed, and is drawn in a fixed order
regardless of race state -- including for drivers who have already retired.

So a decision changes only its own consequences. Moving one car's pit stop
leaves every lap before it identical, and the safety cars and retirements stay
where they were. The pit wall depends on this: it re-runs the race after each
call, and compares strategies under the same luck.

What is stochastic
------------------
  * per-lap driver noise (Gaussian, sigma = driver consistency)
  * race-start performance
  * pit stop stationary time (lognormal-ish, floored)
  * botched pit stops (Bernoulli)
  * overtake resolution (Bernoulli on the modelled probability)
  * safety car deployment (per-lap hazard)
  * mechanical retirement (per-lap hazard)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from ..data.entrants import DRIVERS_BY_ID
from .race_model import Conditions, RaceModel

# Minimum gap between the end of one safety car period and the start of the
# next. Real races effectively never stack neutralisations back to back.
SAFETY_CAR_COOLDOWN_LAPS = 6

DriverStatus = Literal["RUNNING", "RETIRED", "FINISHED"]
EventKind = Literal[
    "RACE_START",
    "OVERTAKE",
    "PIT_STOP",
    "SAFETY_CAR_START",
    "SAFETY_CAR_END",
    "VSC_START",
    "VSC_END",
    "RETIREMENT",
    "FASTEST_LAP",
    "LEAD_CHANGE",
    "RACE_END",
]


@dataclass
class Stint:
    """One continuous run on a single set of tyres."""

    compound: str
    start_lap: int
    end_lap: int | None = None
    laps: int = 0
    average_lap_time_s: float = 0.0
    tyre_age_at_end: int = 0

    def as_dict(self) -> dict:
        return {
            "compound": self.compound,
            "start_lap": self.start_lap,
            "end_lap": self.end_lap,
            "laps": self.laps,
            "average_lap_time_s": round(self.average_lap_time_s, 3),
            "tyre_age_at_end": self.tyre_age_at_end,
        }


@dataclass
class PitStop:
    lap: int
    from_compound: str
    to_compound: str
    stationary_s: float
    total_loss_s: float
    under_safety_car: bool
    tyre_age_at_stop: int

    def as_dict(self) -> dict:
        return {
            "lap": self.lap,
            "from_compound": self.from_compound,
            "to_compound": self.to_compound,
            "stationary_s": round(self.stationary_s, 3),
            "total_loss_s": round(self.total_loss_s, 3),
            "under_safety_car": self.under_safety_car,
            "tyre_age_at_stop": self.tyre_age_at_stop,
        }


@dataclass
class RaceEvent:
    lap: int
    kind: str
    driver_id: str | None
    description: str
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "lap": self.lap,
            "kind": self.kind,
            "driver_id": self.driver_id,
            "description": self.description,
            "detail": self.detail,
        }


@dataclass
class LapRecord:
    """One driver's state at the end of one lap -- the replay's frame data."""

    lap: int
    driver_id: str
    position: int
    lap_time_s: float
    cumulative_time_s: float
    gap_to_leader_s: float
    gap_to_ahead_s: float
    compound: str
    tyre_age: int
    tyre_grip_fraction: float
    fuel_kg: float
    in_pit: bool
    status: str
    under_safety_car: bool

    def as_dict(self) -> dict:
        return {
            "lap": self.lap,
            "driver_id": self.driver_id,
            "position": self.position,
            "lap_time_s": round(self.lap_time_s, 3),
            "cumulative_time_s": round(self.cumulative_time_s, 3),
            "gap_to_leader_s": round(self.gap_to_leader_s, 3),
            "gap_to_ahead_s": round(self.gap_to_ahead_s, 3),
            "compound": self.compound,
            "tyre_age": self.tyre_age,
            "tyre_grip_fraction": round(self.tyre_grip_fraction, 4),
            "fuel_kg": round(self.fuel_kg, 2),
            "in_pit": self.in_pit,
            "status": self.status,
            "under_safety_car": self.under_safety_car,
        }


@dataclass
class RaceEntry:
    """One car's race entry: who, where they start, and on what plan."""

    driver_id: str
    grid_position: int
    starting_compound: str
    planned_stops: list[tuple[int, str]] = field(default_factory=list)  # (lap, compound)


@dataclass
class DriverResult:
    driver_id: str
    code: str
    team_id: str
    finishing_position: int
    grid_position: int
    positions_gained: int
    total_time_s: float
    gap_to_winner_s: float
    best_lap_s: float
    best_lap_number: int
    average_lap_s: float
    laps_completed: int
    status: str
    stints: list[Stint]
    pit_stops: list[PitStop]

    def as_dict(self) -> dict:
        return {
            "driver_id": self.driver_id,
            "code": self.code,
            "team_id": self.team_id,
            "finishing_position": self.finishing_position,
            "grid_position": self.grid_position,
            "positions_gained": self.positions_gained,
            "total_time_s": round(self.total_time_s, 3),
            "gap_to_winner_s": round(self.gap_to_winner_s, 3),
            "best_lap_s": round(self.best_lap_s, 3),
            "best_lap_number": self.best_lap_number,
            "average_lap_s": round(self.average_lap_s, 3),
            "laps_completed": self.laps_completed,
            "status": self.status,
            "stints": [s.as_dict() for s in self.stints],
            "pit_stops": [p.as_dict() for p in self.pit_stops],
        }


@dataclass
class SafetyCarPeriod:
    start_lap: int
    end_lap: int
    kind: str  # SAFETY_CAR / VSC

    def as_dict(self) -> dict:
        return {"start_lap": self.start_lap, "end_lap": self.end_lap, "kind": self.kind}


@dataclass
class RaceResult:
    circuit_id: str
    race_laps: int
    seed: int
    results: list[DriverResult]
    lap_records: list[LapRecord]
    events: list[RaceEvent]
    safety_car_periods: list[SafetyCarPeriod]
    fastest_lap_driver_id: str
    fastest_lap_s: float
    fastest_lap_number: int
    model_summary: dict

    def as_dict(self) -> dict:
        return {
            "circuit_id": self.circuit_id,
            "race_laps": self.race_laps,
            "seed": self.seed,
            "results": [r.as_dict() for r in self.results],
            "lap_records": [r.as_dict() for r in self.lap_records],
            "events": [e.as_dict() for e in self.events],
            "safety_car_periods": [s.as_dict() for s in self.safety_car_periods],
            "fastest_lap": {
                "driver_id": self.fastest_lap_driver_id,
                "time_s": round(self.fastest_lap_s, 3),
                "lap": self.fastest_lap_number,
            },
            "model_summary": self.model_summary,
        }


# --------------------------------------------------------------------------


class _CarState:
    """Mutable per-driver state during a race."""

    __slots__ = (
        "driver_id",
        "grid_position",
        "compound",
        "tyre_age",
        "cumulative_time",
        "position",
        "status",
        "laps_completed",
        "lap_times",
        "stints",
        "pit_stops",
        "pending_stop",
        "gap_ahead",
        "planned_stops",
    )

    def __init__(self, entry: RaceEntry) -> None:
        self.driver_id = entry.driver_id
        self.grid_position = entry.grid_position
        self.compound = entry.starting_compound
        self.tyre_age = 0
        self.cumulative_time = 0.0
        self.position = entry.grid_position
        self.status: str = "RUNNING"
        self.laps_completed = 0
        self.lap_times: list[float] = []
        self.stints: list[Stint] = [Stint(entry.starting_compound, start_lap=1)]
        self.pit_stops: list[PitStop] = []
        self.planned_stops = sorted(entry.planned_stops, key=lambda s: s[0])
        self.pending_stop: tuple[int, str] | None = None
        self.gap_ahead = 999.0


class RaceSimulator:
    """
    Lap-by-lap race simulation with full event recording.

    Usage:
        sim = RaceSimulator(model, entries, seed=42)
        result = sim.run()
    """

    def __init__(
        self,
        model: RaceModel,
        entries: list[RaceEntry],
        *,
        seed: int = 0,
        safety_car_probability: float | None = None,
        enable_safety_car: bool = True,
        enable_reliability: bool = True,
    ) -> None:
        self.model = model
        self.entries = sorted(entries, key=lambda e: e.grid_position)
        self.seed = int(seed)
        streams = [
            np.random.default_rng(s)
            for s in np.random.SeedSequence(self.seed).spawn(4 + len(self.entries))
        ]
        self._start_rng, self._lap_rng, self._sc_rng, self._pass_rng = streams[:4]
        self._pit_rng = {
            e.driver_id: rng for e, rng in zip(self.entries, streams[4:], strict=True)
        }
        self.enable_safety_car = enable_safety_car
        self.enable_reliability = enable_reliability
        self.safety_car_probability = (
            safety_car_probability
            if safety_car_probability is not None
            else model.circuit.definition.safety_car_probability
        )

        self.cars: dict[str, _CarState] = {e.driver_id: _CarState(e) for e in self.entries}
        self.events: list[RaceEvent] = []
        self.lap_records: list[LapRecord] = []
        self.safety_car_periods: list[SafetyCarPeriod] = []

        self._sc_active_until = 0
        self._sc_current: SafetyCarPeriod | None = None
        self._leader_id: str | None = None

    # -- helpers ------------------------------------------------------------

    def _per_lap_sc_hazard(self) -> float:
        """
        Convert a per-race safety car probability into a per-lap hazard.

        Treating deployments as a Bernoulli trial on each eligible lap:

            P(at least one) = 1 - (1 - h)^N_eligible
            =>  h = 1 - (1 - P)^(1 / N_eligible)

        `N_eligible` is the count of laps on which a deployment can actually
        start -- neither the opening lap nor the final lap qualifies. Using the
        full race distance here instead would systematically undershoot the
        circuit's published rate, by roughly 2/N.
        """
        eligible = max(1, self.model.race_laps - 2)
        p = float(np.clip(self.safety_car_probability, 0.0, 0.95))
        return 1.0 - (1.0 - p) ** (1.0 / eligible)

    def _per_lap_dnf_hazard(self, reliability: float) -> float:
        """Same conversion for mechanical retirements."""
        n = max(1, self.model.race_laps)
        p = float(
            np.clip(
                self.model.params.base_dnf_probability_per_race * (2.0 - reliability),
                0.0,
                0.6,
            )
        )
        return 1.0 - (1.0 - p) ** (1.0 / n)

    def _running_cars(self) -> list[_CarState]:
        return [c for c in self.cars.values() if c.status == "RUNNING"]

    def _order(self) -> list[_CarState]:
        """Cars in race order: running cars by elapsed time, retirees last."""
        running = sorted(self._running_cars(), key=lambda c: c.cumulative_time)
        retired = sorted(
            (c for c in self.cars.values() if c.status != "RUNNING"),
            key=lambda c: (-c.laps_completed, c.cumulative_time),
        )
        return running + retired

    def _log(self, lap: int, kind: str, driver_id: str | None, description: str, **detail) -> None:
        self.events.append(RaceEvent(lap, kind, driver_id, description, detail))

    # -- race phases --------------------------------------------------------

    def _apply_race_start(self) -> None:
        """
        Lap-1 grid effect.

        Starting further back costs time through traffic and the first-corner
        concertina, modelled as a per-slot penalty plus a driver-specific start
        performance draw. This is applied as an offset to elapsed time before
        lap 1 is run, so the field is already spread when racing begins.
        """
        p = self.model.params
        for car in self.cars.values():
            pace = self.model.pace[car.driver_id]
            grid_penalty = p.grid_position_time_penalty_s * (car.grid_position - 1)
            start_draw = self._start_rng.normal(pace.start_delta_s, p.start_performance_sigma_s)
            car.cumulative_time += max(0.0, grid_penalty + start_draw)
        self._log(0, "RACE_START", None, f"Race start, {len(self.cars)} cars away cleanly")

    def _maybe_deploy_safety_car(self, lap: int) -> bool:
        p = self.model.params
        roll = self._sc_rng.random()
        duration = int(
            self._sc_rng.integers(p.safety_car_min_laps, p.safety_car_max_laps + 1)
        )
        if not self.enable_safety_car:
            return False
        if lap <= self._sc_active_until:
            return True
        if lap <= 1 or lap >= self.model.race_laps:
            return False
        # Cooldown after a period ends. Without it the model can deploy again
        # on the lap the previous safety car comes in, which stacks
        # neutralisations in a way real races do not: three periods inside
        # twenty-five laps was reachable, leaving over half the race behind the
        # safety car. This bounds that without changing P(at least one).
        if (
            self.safety_car_periods
            and lap < self._sc_active_until + SAFETY_CAR_COOLDOWN_LAPS
        ):
            return False

        if roll < self._per_lap_sc_hazard():
            self._sc_active_until = min(self.model.race_laps, lap + duration - 1)
            self._sc_current = SafetyCarPeriod(lap, self._sc_active_until, "SAFETY_CAR")
            self.safety_car_periods.append(self._sc_current)
            self._log(
                lap,
                "SAFETY_CAR_START",
                None,
                f"Safety car deployed, expected {duration} laps",
                duration=duration,
            )
            return True
        return False

    def _bunch_field(self, lap: int) -> None:
        """
        Compress gaps behind the safety car.

        Each car's gap to the one ahead is pulled down towards a nominal
        queueing distance of about 1.1 s. This is where a safety car creates
        and destroys races: a driver who has built a 20 s lead loses it.
        """
        order = sorted(self._running_cars(), key=lambda c: c.cumulative_time)
        if not order:
            return
        leader_time = order[0].cumulative_time
        for i, car in enumerate(order):
            target = leader_time + 1.1 * i
            # Converge rather than snap, so a multi-lap SC bunches progressively.
            car.cumulative_time += 0.55 * (target - car.cumulative_time)

    def _resolve_pit_stop(self, car: _CarState, lap: int, under_sc: bool) -> float:
        """Execute a planned stop, returning the total time loss in seconds."""
        _, new_compound = car.pending_stop  # type: ignore[misc]
        pace = self.model.pace[car.driver_id]
        rng = self._pit_rng[car.driver_id]

        stationary = max(
            self.model.params.stationary_time_floor_s,
            rng.normal(pace.pit_crew_mean_s, pace.pit_crew_sigma_s),
        )
        if rng.random() < self.model.params.botched_stop_probability:
            stationary += self.model.params.botched_stop_extra_s
            self._log(
                lap,
                "PIT_STOP",
                car.driver_id,
                f"{pace.code} slow stop, {stationary:.1f}s stationary",
                stationary_s=round(stationary, 2),
            )

        transit = self.model.pit_stop_loss_s(under_sc)
        total_loss = transit + stationary

        stop = PitStop(
            lap=lap,
            from_compound=car.compound,
            to_compound=new_compound,
            stationary_s=stationary,
            total_loss_s=total_loss,
            under_safety_car=under_sc,
            tyre_age_at_stop=car.tyre_age,
        )
        car.pit_stops.append(stop)

        # Close out the stint being ended.
        current = car.stints[-1]
        current.end_lap = lap
        current.laps = lap - current.start_lap + 1
        current.tyre_age_at_end = car.tyre_age
        if car.lap_times:
            stint_laps = car.lap_times[-current.laps :]
            current.average_lap_time_s = float(np.mean(stint_laps))

        car.stints.append(Stint(new_compound, start_lap=lap + 1))
        car.compound = new_compound
        car.tyre_age = 0
        car.pending_stop = None

        detail = stop.as_dict()
        detail.pop("lap", None)  # `lap` is already a positional field on the event
        self._log(
            lap,
            "PIT_STOP",
            car.driver_id,
            f"{pace.code} pits from {stop.from_compound} to {new_compound}, "
            f"{total_loss:.1f}s lost",
            **detail,
        )
        return total_loss

    def _resolve_overtakes(self, lap: int, under_sc: bool) -> None:
        """
        Resolve position battles for this lap.

        Racing is neutralised behind the safety car, so no passes are attempted
        while it is out. Otherwise each car within the dirty-air window of the
        car ahead gets one attempt, evaluated on *clean* pace difference so a
        car that is only quicker because of DRS does not automatically pass.

        A successful pass is applied by placing the overtaking car 0.35 s ahead
        of its victim in elapsed time -- the standard lap-discretised
        representation of a completed move.
        """
        rolls = dict(zip(self.cars, self._pass_rng.random(len(self.cars)), strict=True))
        if under_sc:
            return

        order = sorted(self._running_cars(), key=lambda c: c.cumulative_time)
        for i in range(1, len(order)):
            behind = order[i]
            ahead = order[i - 1]
            gap = behind.cumulative_time - ahead.cumulative_time
            if gap > self.model.params.dirty_air_threshold_s:
                continue

            pace_behind = self.model.clean_lap_time_s(
                behind.driver_id, lap, behind.compound, behind.tyre_age
            )
            pace_ahead = self.model.clean_lap_time_s(
                ahead.driver_id, lap, ahead.compound, ahead.tyre_age
            )
            advantage = pace_ahead - pace_behind  # positive = behind is faster
            if advantage <= 0:
                continue

            probability = self.model.overtake_probability(
                advantage, self.model.pace[behind.driver_id].racecraft
            )
            if rolls[behind.driver_id] >= probability:
                continue

            # Complete the move.
            behind.cumulative_time = ahead.cumulative_time - 0.35
            ahead.cumulative_time += 0.15  # the defending car loses a little time
            self._log(
                lap,
                "OVERTAKE",
                behind.driver_id,
                f"{self.model.pace[behind.driver_id].code} passes "
                f"{self.model.pace[ahead.driver_id].code} for P{i}",
                overtaken_driver_id=ahead.driver_id,
                position=i,
                pace_advantage_s=round(advantage, 3),
                probability=round(probability, 3),
            )

    # -- main loop ----------------------------------------------------------

    def run(self) -> RaceResult:
        model = self.model
        total_laps = model.race_laps

        self._apply_race_start()

        fastest_time = float("inf")
        fastest_driver = self.entries[0].driver_id
        fastest_lap_number = 1

        for lap in range(1, total_laps + 1):
            under_sc = self._maybe_deploy_safety_car(lap)
            if under_sc and self._sc_current and lap == self._sc_current.end_lap:
                self._log(lap, "SAFETY_CAR_END", None, "Safety car in this lap")

            # Snapshot the order used for traffic effects, taken before any car
            # runs this lap so every driver sees the same reference state.
            pre_order = sorted(self._running_cars(), key=lambda c: c.cumulative_time)
            gaps: dict[str, float] = {}
            for i, car in enumerate(pre_order):
                gaps[car.driver_id] = (
                    999.0
                    if i == 0
                    else car.cumulative_time - pre_order[i - 1].cumulative_time
                )

            for entry in self.entries:
                car = self.cars[entry.driver_id]
                pace = model.pace[car.driver_id]

                # Draw every random number unconditionally to keep the stream
                # position independent of race state (see module docstring).
                noise = self._lap_rng.normal(0.0, pace.consistency_sigma_s)
                dnf_roll = self._lap_rng.random()

                if car.status != "RUNNING":
                    continue

                if self.enable_reliability and lap > 1:
                    if dnf_roll < self._per_lap_dnf_hazard(pace.reliability):
                        car.status = "RETIRED"
                        self._log(
                            lap,
                            "RETIREMENT",
                            car.driver_id,
                            f"{pace.code} retires with a technical problem",
                        )
                        continue

                # Schedule a stop if one is planned for this lap.
                for stop_lap, compound in car.planned_stops:
                    if stop_lap == lap and car.pending_stop is None:
                        car.pending_stop = (stop_lap, compound)
                        break

                lap_time = model.clean_lap_time_s(
                    car.driver_id, lap, car.compound, car.tyre_age
                )
                lap_time += model.traffic_delta_s(
                    gaps.get(car.driver_id, 999.0),
                    drs_enabled=lap > 2 and not under_sc,
                )
                lap_time += noise

                if under_sc:
                    lap_time = (
                        model.clean_lap_time_s(car.driver_id, lap, car.compound, car.tyre_age)
                        * model.params.safety_car_lap_time_multiplier
                    )

                pit_loss = 0.0
                pitted = False
                if car.pending_stop is not None:
                    pit_loss = self._resolve_pit_stop(car, lap, under_sc)
                    pitted = True

                lap_time += pit_loss
                car.cumulative_time += lap_time
                car.lap_times.append(lap_time)
                car.laps_completed = lap
                if not pitted:
                    car.tyre_age += 1

                # Fastest lap tracking ignores pit and safety car laps.
                if not pitted and not under_sc and lap_time < fastest_time:
                    fastest_time = lap_time
                    fastest_driver = car.driver_id
                    fastest_lap_number = lap

            if under_sc:
                self._bunch_field(lap)
            self._resolve_overtakes(lap, under_sc)

            self._record_lap(lap, under_sc)

            leader = self._order()[0] if self._order() else None
            if leader and leader.driver_id != self._leader_id:
                if self._leader_id is not None:
                    self._log(
                        lap,
                        "LEAD_CHANGE",
                        leader.driver_id,
                        f"{model.pace[leader.driver_id].code} takes the lead",
                    )
                self._leader_id = leader.driver_id

        self._log(
            total_laps,
            "FASTEST_LAP",
            fastest_driver,
            f"Fastest lap {fastest_time:.3f}s by {model.pace[fastest_driver].code} "
            f"on lap {fastest_lap_number}",
            time_s=round(fastest_time, 3),
            lap_number=fastest_lap_number,
        )
        self._log(total_laps, "RACE_END", None, "Chequered flag")

        return RaceResult(
            circuit_id=model.circuit.id,
            race_laps=total_laps,
            seed=self.seed,
            results=self._build_results(),
            lap_records=self.lap_records,
            events=self.events,
            safety_car_periods=self.safety_car_periods,
            fastest_lap_driver_id=fastest_driver,
            fastest_lap_s=fastest_time,
            fastest_lap_number=fastest_lap_number,
            model_summary=model.summary(),
        )

    def _record_lap(self, lap: int, under_sc: bool) -> None:
        order = self._order()
        leader_time = order[0].cumulative_time if order else 0.0
        for position, car in enumerate(order, start=1):
            car.position = position
            tyre = self.model.tyre_model(car.compound, car.driver_id)
            grip = float(
                tyre.grip_fraction(car.tyre_age, self.model.fuel_mass_at_lap(lap))
            )
            gap_ahead = (
                0.0
                if position == 1
                else car.cumulative_time - order[position - 2].cumulative_time
            )
            self.lap_records.append(
                LapRecord(
                    lap=lap,
                    driver_id=car.driver_id,
                    position=position,
                    lap_time_s=car.lap_times[-1] if car.lap_times else 0.0,
                    cumulative_time_s=car.cumulative_time,
                    gap_to_leader_s=car.cumulative_time - leader_time,
                    gap_to_ahead_s=gap_ahead,
                    compound=car.compound,
                    tyre_age=car.tyre_age,
                    tyre_grip_fraction=grip,
                    fuel_kg=self.model.fuel_mass_at_lap(lap + 1),
                    in_pit=any(p.lap == lap for p in car.pit_stops),
                    status=car.status,
                    under_safety_car=under_sc,
                )
            )

    def _build_results(self) -> list[DriverResult]:
        order = self._order()
        winner_time = order[0].cumulative_time if order else 0.0
        results: list[DriverResult] = []

        for position, car in enumerate(order, start=1):
            pace = self.model.pace[car.driver_id]
            driver = DRIVERS_BY_ID[car.driver_id]

            # Close the final stint.
            if car.stints and car.stints[-1].end_lap is None:
                final = car.stints[-1]
                final.end_lap = car.laps_completed
                final.laps = max(0, final.end_lap - final.start_lap + 1)
                final.tyre_age_at_end = car.tyre_age
                if car.lap_times and final.laps > 0:
                    final.average_lap_time_s = float(np.mean(car.lap_times[-final.laps :]))

            clean_laps = [t for t in car.lap_times if t < np.inf]
            best = float(min(clean_laps)) if clean_laps else 0.0
            best_lap_number = (
                int(np.argmin(clean_laps)) + 1 if clean_laps else 0
            )
            status = "FINISHED" if car.status == "RUNNING" else car.status

            results.append(
                DriverResult(
                    driver_id=car.driver_id,
                    code=pace.code,
                    team_id=driver.team_id,
                    finishing_position=position,
                    grid_position=car.grid_position,
                    positions_gained=car.grid_position - position,
                    total_time_s=car.cumulative_time,
                    gap_to_winner_s=car.cumulative_time - winner_time,
                    best_lap_s=best,
                    best_lap_number=best_lap_number,
                    average_lap_s=float(np.mean(clean_laps)) if clean_laps else 0.0,
                    laps_completed=car.laps_completed,
                    status=status,
                    stints=car.stints,
                    pit_stops=car.pit_stops,
                )
            )
        return results


def default_stop_lap(race_laps: int, index: int) -> int:
    """
    The lap the `index`-th car pits on when nobody has chosen a strategy.

    Around half distance, staggered so the field does not stop all at once, and
    always before the final lap however short the race is.
    """
    mid = race_laps // 2
    return min(race_laps - 1, max(min(8, mid), mid - 3 + (index % 7)))


def default_entries(
    model: RaceModel,
    *,
    grid: list[str] | None = None,
    starting_compound: str = "MEDIUM",
    stop_laps: dict[str, list[tuple[int, str]]] | None = None,
) -> list[RaceEntry]:
    """
    Build a sensible default entry list: a one-stop plan for everyone, with the
    stop window staggered across the field so the simulation does not have all
    twenty cars pitting on the same lap.
    """
    order = grid or model.driver_ids
    stop_laps = stop_laps or {}
    entries: list[RaceEntry] = []
    for i, driver_id in enumerate(order):
        planned = stop_laps.get(
            driver_id, [(default_stop_lap(model.race_laps, i), "HARD")]
        )
        entries.append(
            RaceEntry(
                driver_id=driver_id,
                grid_position=i + 1,
                starting_compound=starting_compound,
                planned_stops=planned,
            )
        )
    return entries
