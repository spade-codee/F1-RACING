"""
Shared race model.

Both the detailed single-race engine (which records every event so a race can
be replayed) and the vectorised Monte Carlo engine (which runs thousands of
races and reports distributions) consume this module. Keeping the pace model
in one place is what makes them agree: a single simulation is one sample from
the same distribution the ensemble explores, not a different model that happens
to look similar.

The lap-time composition is:

    lap_time = base_pace(driver, car, circuit)          [QSS solver]
             + fuel_effect * fuel_mass                  [QSS-derived coefficient]
             + tyre_delta(compound, age)                [tyre model x grip sensitivity]
             - track_evolution(lap)                     [linear grip gain]
             + dirty_air(gap_ahead)                     [operational model]
             - drs_benefit(gap_ahead)                   [operational model]
             + epsilon                                  [driver consistency]

Only the last term is random in a single lap. Everything else is deterministic
given the race state, which is why a fixed seed reproduces a race exactly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from ..data.circuits.loader import LoadedCircuit, _build_vehicle, load_circuit
from ..data.entrants import DRIVERS_BY_ID, TEAMS_BY_ID, Driver, Team
from ..models.laptime import solve_lap
from ..models.parameters import (
    DRY_COMPOUNDS,
    REFERENCE_CAR,
    REFERENCE_RACE,
    TYRE_COMPOUNDS,
    RaceParameters,
)
from ..models.tyre import TyreModel


@dataclass(frozen=True)
class Conditions:
    """Environmental and session conditions for a race."""

    track_temp_c: float = 38.0
    air_temp_c: float = 24.0
    rain_probability: float = 0.0
    humidity_pct: float = 55.0
    wind_kph: float = 8.0
    is_wet: bool = False

    @property
    def label(self) -> str:
        if self.is_wet:
            return "WET"
        if self.rain_probability >= 0.55:
            return "RAIN LIKELY"
        if self.rain_probability >= 0.25:
            return "RAIN RISK"
        return "DRY"


@dataclass
class DriverPace:
    """Per-driver deterministic pace, derived from the physical models."""

    driver_id: str
    code: str
    team_id: str
    colour: str
    base_lap_time_s: float  # zero fuel, fresh fastest compound, no DRS
    qualifying_lap_time_s: float
    consistency_sigma_s: float
    tyre_management: float
    racecraft: float
    start_delta_s: float
    wet_skill: float
    reliability: float
    pit_crew_mean_s: float
    pit_crew_sigma_s: float


@lru_cache(maxsize=256)
def _solve_driver_base_pace(
    circuit_id: str, driver_id: str, air_temp_c: float, wet: bool
) -> float:
    """
    Solve this driver's zero-fuel reference lap through the QSS model.

    Cached because it is the expensive part of setting up a race (one full lap
    solve per driver) and depends only on arguments that are constant for the
    whole race.

    Driver pace enters as a grip scale rather than a time offset. That is the
    physically coherent choice: a driver who is not extracting the last of the
    tyre carries less speed through the corners and brakes earlier, so the
    penalty is larger at a corner-dominated circuit like Monaco than at Monza.
    A flat time penalty would get that backwards.
    """
    circuit = load_circuit(circuit_id)
    driver = DRIVERS_BY_ID[driver_id]
    team = TEAMS_BY_ID[driver.team_id]

    grip = driver.pace_scale
    if wet:
        grip *= driver.wet_skill

    model = _build_vehicle(
        circuit.definition, fuel_kg=0.0, air_temp_c=air_temp_c, grip_scale=grip
    )
    car = model.params.with_power_scale(team.power_scale)
    # Team aero specification.
    car = type(car)(
        **{
            **{f: getattr(car, f) for f in car.__dataclass_fields__},
            "downforce_area_m2": car.downforce_area_m2 * team.downforce_scale,
            "drag_area_m2": car.drag_area_m2 * team.drag_scale,
        }
    )
    model.params = car
    return solve_lap(circuit.geometry, model, use_drs=False).lap_time_s


class RaceModel:
    """
    Everything needed to evaluate a lap time for any driver in any race state.

    Constructed once per race configuration; both simulation engines share an
    instance, which is what guarantees they model the same race.
    """

    def __init__(
        self,
        circuit_id: str,
        driver_ids: list[str],
        *,
        conditions: Conditions | None = None,
        race_laps: int | None = None,
        params: RaceParameters | None = None,
        pit_loss_s: float | None = None,
    ) -> None:
        self.circuit: LoadedCircuit = load_circuit(circuit_id)
        self.conditions = conditions or Conditions()
        self.params = params or REFERENCE_RACE
        self.driver_ids = list(driver_ids)
        self.race_laps = int(race_laps or self.circuit.definition.race_laps)
        self.pit_loss_s = float(
            pit_loss_s
            if pit_loss_s is not None
            else self.circuit.definition.pit_lane_loss_s
        )

        self.grip_sensitivity_s = self.circuit.grip_sensitivity_s
        self.fuel_effect_s_per_kg = self.circuit.fuel_effect_s_per_kg
        self.tyre_severity = self.circuit.tyre_severity

        # Fuel burn scales with lap distance relative to the 5.5 km reference.
        self.fuel_per_lap_kg = (
            self.params.fuel_burn_kg_per_lap_reference
            * (self.circuit.geometry.length_m / 5500.0)
            # Higher full-throttle share burns more fuel per kilometre.
            * (0.80 + 0.40 * self.circuit.characteristics.full_throttle_fraction)
        )
        # Fuel required for the distance, capped at tank capacity. If the
        # requirement exceeds the tank the field must lift-and-coast, which the
        # model represents by carrying the shortfall as a per-lap time penalty
        # rather than by silently violating the regulations.
        required = self.fuel_per_lap_kg * self.race_laps + self.params.starting_fuel_margin_kg
        capacity = REFERENCE_CAR.fuel_capacity_kg
        self.starting_fuel_kg = min(required, capacity)
        shortfall_kg = max(0.0, required - capacity)
        # Saving 1 kg of fuel over a race costs roughly the same lap time as
        # carrying it, so the penalty is the shortfall spread over the race.
        self.fuel_saving_penalty_s = (
            self.circuit.fuel_effect_s_per_kg * shortfall_kg
            if self.race_laps > 0
            else 0.0
        )

        self.pace: dict[str, DriverPace] = {}
        for driver_id in self.driver_ids:
            self.pace[driver_id] = self._build_pace(driver_id)

        self._tyre_models: dict[str, TyreModel] = {}

    # -- setup --------------------------------------------------------------

    def _build_pace(self, driver_id: str) -> DriverPace:
        driver: Driver = DRIVERS_BY_ID[driver_id]
        team: Team = TEAMS_BY_ID[driver.team_id]
        base = _solve_driver_base_pace(
            self.circuit.id,
            driver_id,
            self.conditions.air_temp_c,
            self.conditions.is_wet,
        )
        return DriverPace(
            driver_id=driver_id,
            code=driver.code,
            team_id=team.id,
            colour=team.colour,
            base_lap_time_s=base,
            qualifying_lap_time_s=base + driver.qualifying_delta_s,
            consistency_sigma_s=driver.consistency_sigma_s,
            tyre_management=driver.tyre_management,
            racecraft=driver.racecraft,
            start_delta_s=driver.start_delta_s,
            wet_skill=driver.wet_skill,
            reliability=team.reliability,
            pit_crew_mean_s=team.pit_crew_mean_s,
            pit_crew_sigma_s=team.pit_crew_sigma_s,
        )

    def tyre_model(self, compound: str, driver_id: str | None = None) -> TyreModel:
        """
        Tyre model for a compound, optionally adjusted for a driver's tyre
        management. Cached per (compound, driver) pair.
        """
        key = f"{compound}:{driver_id or '-'}"
        cached = self._tyre_models.get(key)
        if cached is not None:
            return cached

        compound_params = TYRE_COMPOUNDS[compound]
        if driver_id is not None:
            management = self.pace[driver_id].tyre_management
            compound_params = type(compound_params)(
                **{
                    **{
                        f: getattr(compound_params, f)
                        for f in compound_params.__dataclass_fields__
                    },
                    "wear_rate_per_lap": compound_params.wear_rate_per_lap * management,
                    "cliff_rate_per_lap2": compound_params.cliff_rate_per_lap2 * management,
                }
            )

        model = TyreModel(
            compound_params,
            severity=self.tyre_severity,
            track_temp_c=self.conditions.track_temp_c,
        )
        self._tyre_models[key] = model
        return model

    # -- lap-time components ------------------------------------------------

    def fuel_mass_at_lap(self, lap: int) -> float:
        """Fuel remaining at the start of a lap (1-indexed)."""
        burned = self.fuel_per_lap_kg * max(0, lap - 1)
        return max(0.0, self.starting_fuel_kg - burned)

    def track_evolution_s(self, lap: int) -> float:
        """
        Grip gained as rubber goes down, as a time credit.

        Modelled as a saturating curve rather than a straight line: most of the
        improvement arrives in the first third of the race, which is when the
        racing line actually rubbers in.
        """
        if self.race_laps <= 1:
            return 0.0
        progress = (lap - 1) / (self.race_laps - 1)
        return self.params.track_evolution_total_s * (1.0 - np.exp(-3.0 * progress)) / (
            1.0 - np.exp(-3.0)
        )

    def tyre_delta_s(self, compound: str, age_laps: float, driver_id: str, fuel_kg: float) -> float:
        """Lap time lost to compound choice and tyre age, in seconds."""
        model = self.tyre_model(compound, driver_id)
        return float(
            model.lap_time_delta_s(age_laps, self.grip_sensitivity_s, fuel_kg)
        )

    def clean_lap_time_s(
        self,
        driver_id: str,
        lap: int,
        compound: str,
        tyre_age: float,
    ) -> float:
        """
        Lap time with no traffic, no DRS and no random noise.

        This is the deterministic backbone of the model. The strategy engine
        evaluates strategies against exactly this function, which is why a
        strategy's predicted race time and the simulation's race time agree in
        expectation.
        """
        pace = self.pace[driver_id]
        fuel = self.fuel_mass_at_lap(lap)
        return (
            pace.base_lap_time_s
            + self.fuel_effect_s_per_kg * fuel
            + self.tyre_delta_s(compound, tyre_age, driver_id, fuel)
            - self.track_evolution_s(lap)
            + self.fuel_saving_penalty_s
        )

    def traffic_delta_s(self, gap_ahead_s: float, drs_enabled: bool) -> float:
        """
        Net lap-time effect of running behind another car.

        Two competing effects inside the same gap window:
          - dirty air costs time, growing as the gap closes
          - DRS gains time, available inside one second

        Below about 0.6 s the dirty-air penalty dominates, which is why a car
        can be quicker sitting 0.8 s back than 0.2 s back. That non-monotonicity
        is deliberate -- it is the mechanism behind a real DRS train.
        """
        p = self.params
        if gap_ahead_s >= p.dirty_air_threshold_s:
            return 0.0

        closeness = 1.0 - (gap_ahead_s / p.dirty_air_threshold_s)
        dirty_air = p.dirty_air_max_loss_s * closeness**1.6

        drs_gain = 0.0
        if drs_enabled and gap_ahead_s <= p.drs_gap_threshold_s:
            drs_gain = p.drs_benefit_s * (1.0 - gap_ahead_s / p.drs_gap_threshold_s) ** 0.5

        return dirty_air - drs_gain

    def overtake_probability(self, pace_delta_s: float, racecraft: float) -> float:
        """
        Probability that a faster car completes a pass on a given lap.

        A logistic function of the pace advantage, scaled by how hard the
        circuit is to pass at:

            P = sigma(k * racecraft * (delta - threshold)) * (1 - difficulty)

        `pace_delta_s` is how much faster the following car is per lap. At
        Monaco the (1 - difficulty) factor drives this to near zero regardless
        of pace, which is the intended behaviour.
        """
        p = self.params
        difficulty = self.circuit.definition.overtaking_difficulty
        x = p.base_overtake_sensitivity * racecraft * (
            pace_delta_s - p.overtake_pace_threshold_s
        )
        logistic = 1.0 / (1.0 + np.exp(-3.2 * x))
        return float(np.clip(logistic * (1.0 - difficulty), 0.0, 0.95))

    def pit_stop_loss_s(self, under_safety_car: bool = False) -> float:
        """Pit lane transit loss, cheaper when the field is running slowly."""
        if under_safety_car:
            return self.pit_loss_s * self.params.safety_car_pit_loss_fraction
        return self.pit_loss_s

    # -- convenience --------------------------------------------------------

    def available_compounds(self) -> tuple[str, ...]:
        if self.conditions.is_wet:
            return ("INTERMEDIATE", "WET")
        return DRY_COMPOUNDS

    def summary(self) -> dict:
        """Model constants, surfaced so the UI can show its own working."""
        return {
            "circuit_id": self.circuit.id,
            "race_laps": self.race_laps,
            "lap_distance_m": self.circuit.geometry.length_m,
            "grip_sensitivity_s_per_grip": self.grip_sensitivity_s,
            "fuel_effect_s_per_kg": self.fuel_effect_s_per_kg,
            "fuel_per_lap_kg": self.fuel_per_lap_kg,
            "starting_fuel_kg": self.starting_fuel_kg,
            "tyre_severity_index": self.tyre_severity,
            "pit_loss_s": self.pit_loss_s,
            "overtaking_difficulty": self.circuit.definition.overtaking_difficulty,
        }
