"""Simulation request/response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .common import ModelAssumptions, Schema

SIMULATION_ASSUMPTIONS = ModelAssumptions(
    model_name="Lap-discretised stochastic race simulation",
    provenance="SIMULATED",
    assumptions=[
        "The race is simulated one lap at a time; within-lap position is "
        "interpolated for display only.",
        "Lap time is the deterministic model plus a Gaussian consistency term.",
        "Overtaking is resolved probabilistically from clean pace difference, "
        "scaled by the circuit's overtaking difficulty.",
        "Safety car deployments follow a per-lap hazard calibrated so the "
        "per-race rate matches the circuit's published base rate.",
        "A fixed seed reproduces a race exactly.",
    ],
    limitations=[
        "A car can gain at most one position per lap.",
        "Damage, penalties, driver error and weather transitions are not "
        "modelled.",
        "Fuel saving, tyre management within a stint and ERS deployment "
        "strategy are not driver-controllable.",
    ],
)


class ConditionsSchema(Schema):
    track_temp_c: float = Field(default=38.0, ge=-5.0, le=65.0)
    air_temp_c: float = Field(default=24.0, ge=-10.0, le=50.0)
    rain_probability: float = Field(default=0.0, ge=0.0, le=1.0)
    humidity_pct: float = Field(default=55.0, ge=0.0, le=100.0)
    wind_kph: float = Field(default=8.0, ge=0.0, le=120.0)
    is_wet: bool = False


class StopSchema(Schema):
    lap: int = Field(ge=1)
    compound: Literal["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"]


class EntrySchema(Schema):
    driver_id: str
    grid_position: int = Field(ge=1, le=30)
    starting_compound: Literal["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"] = "MEDIUM"
    stops: list[StopSchema] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _stops_ascending(self) -> "EntrySchema":
        laps = [s.lap for s in self.stops]
        if laps != sorted(laps):
            raise ValueError("stop laps must be in ascending order")
        if len(set(laps)) != len(laps):
            raise ValueError("two stops cannot be scheduled on the same lap")
        return self


class RaceSimulationRequest(Schema):
    circuit_id: str
    race_laps: int | None = Field(default=None, ge=3, le=100)
    entries: list[EntrySchema] = Field(default_factory=list, max_length=24)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    safety_car_probability: float | None = Field(default=None, ge=0.0, le=0.95)
    pit_loss_s: float | None = Field(default=None, ge=8.0, le=60.0)
    enable_safety_car: bool = True
    enable_reliability: bool = True

    @model_validator(mode="after")
    def _unique_entries(self) -> "RaceSimulationRequest":
        ids = [e.driver_id for e in self.entries]
        if len(set(ids)) != len(ids):
            raise ValueError("each driver may appear only once in the entry list")
        grid = [e.grid_position for e in self.entries]
        if len(set(grid)) != len(grid):
            raise ValueError("two cars cannot share a grid position")
        return self


class MonteCarloRequest(Schema):
    circuit_id: str
    race_laps: int | None = Field(default=None, ge=3, le=100)
    entries: list[EntrySchema] = Field(default_factory=list, max_length=24)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    n_simulations: int = Field(default=1000, ge=10, le=50_000)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    safety_car_probability: float | None = Field(default=None, ge=0.0, le=0.95)
    pit_loss_s: float | None = Field(default=None, ge=8.0, le=60.0)
    stop_window_laps: int = Field(default=3, ge=0, le=10)
    enable_reliability: bool = True
    focus_driver_id: str | None = None

    @field_validator("n_simulations")
    @classmethod
    def _sane_count(cls, v: int) -> int:
        # Above ~50k the wall time and the memory for the (S, D) state matrices
        # stop being interactive; the marginal precision gain on a probability
        # is under a tenth of a percentage point.
        return v


class PitWallRequest(Schema):
    circuit_id: str
    driver_id: str
    race_laps: int | None = Field(default=None, ge=10, le=100)
    grid_position: int = Field(default=1, ge=1, le=10)
    starting_compound: Literal["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"] = "MEDIUM"
    stops: list[StopSchema] = Field(default_factory=list, max_length=6)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def _stops_ascending(self) -> "PitWallRequest":
        laps = [s.lap for s in self.stops]
        if laps != sorted(set(laps)):
            raise ValueError("stops must be on different laps, in ascending order")
        return self


class PitWallOutcome(Schema):
    stops: list[StopSchema]
    position: int
    total_time_s: float
    finished: bool


class PitWallDebriefSchema(Schema):
    yours: PitWallOutcome
    used_two_compounds: bool
    default_plan: PitWallOutcome
    best_one_stop: PitWallOutcome
    alternatives: list[PitWallOutcome]


class SeasonRequest(Schema):
    calendar: list[str] = Field(default_factory=list, max_length=24)
    n_seasons: int = Field(default=2000, ge=100, le=10_000)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    uncertainty: float = Field(
        default=1.0,
        ge=0.0,
        le=3.0,
        description="Scales how far form may drift from the baseline. 0 = not at all.",
    )


class SimulationSummarySchema(Schema):
    job_id: str
    status: str
    circuit_id: str
    n_simulations: int
    seed: int
    created_at: float


class ModelSummarySchema(Schema):
    circuit_id: str
    race_laps: int
    lap_distance_m: float
    grip_sensitivity_s_per_grip: float
    fuel_effect_s_per_kg: float
    fuel_per_lap_kg: float
    starting_fuel_kg: float
    tyre_severity_index: float
    pit_loss_s: float
    overtaking_difficulty: float
