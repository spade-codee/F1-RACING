"""Strategy analysis schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .common import ModelAssumptions, Schema
from .simulation import ConditionsSchema

Compound = Literal["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"]

STRATEGY_ASSUMPTIONS = ModelAssumptions(
    model_name="Exact deterministic strategy optimiser",
    provenance="MODEL_OUTPUT",
    assumptions=[
        "Total race time decomposes into a strategy-independent term plus a "
        "tyre term plus pit losses, so strategies can be compared exactly on "
        "the latter two alone.",
        "Tyre cost depends only on compound and age within the stint, never on "
        "which lap of the race it falls.",
        "The optimal stint split is solved by dynamic programming, so the "
        "result is the true optimum of the deterministic model rather than the "
        "best of a sampled set.",
        "Pit loss combines the circuit's pit lane transit time with the team's "
        "mean stationary time.",
    ],
    limitations=[
        "The deterministic optimum ignores traffic, safety cars and pit stop "
        "variance. Use the Monte Carlo ranking to account for those.",
        "Track position is not valued: a strategy that is theoretically faster "
        "but emerges in traffic may lose in practice.",
        "The undercut and overcut are not modelled deterministically; they "
        "emerge only in the stochastic simulation.",
    ],
)


class StintSchema(Schema):
    compound: str
    start_lap: int
    end_lap: int
    laps: int
    tyre_cost_s: float
    end_grip_fraction: float
    end_condition: str


class StrategySchema(Schema):
    strategy_id: str
    label: str
    compounds: list[str]
    stints: list[StintSchema]
    stop_laps: list[int]
    n_stops: int
    tyre_cost_s: float
    pit_cost_s: float
    relative_cost_s: float
    expected_race_time_s: float
    best_case_s: float
    worst_case_s: float
    risk_index: float
    max_stint_grip_loss: float
    feasible: bool
    notes: list[str] = Field(default_factory=list)
    delta_to_best_s: float = 0.0


class StrategyConstraintsSchema(Schema):
    min_stops: int = Field(default=1, ge=0, le=4)
    max_stops: int = Field(default=2, ge=0, le=4)
    min_stint_laps: int = Field(default=6, ge=1, le=60)
    max_stint_laps: int = Field(default=45, ge=2, le=100)
    allowed_compounds: list[Compound] = Field(
        default_factory=lambda: ["SOFT", "MEDIUM", "HARD"]
    )
    starting_compound: Compound | None = None
    require_two_compounds: bool = True

    @model_validator(mode="after")
    def _coherent(self) -> "StrategyConstraintsSchema":
        if self.max_stops < self.min_stops:
            raise ValueError("max_stops must be >= min_stops")
        if self.max_stint_laps < self.min_stint_laps:
            raise ValueError("max_stint_laps must be >= min_stint_laps")
        if not self.allowed_compounds:
            raise ValueError("at least one compound must be allowed")
        if self.require_two_compounds and len(set(self.allowed_compounds)) < 2:
            raise ValueError(
                "require_two_compounds needs at least two distinct allowed compounds"
            )
        return self


class StrategyAnalyseRequest(Schema):
    circuit_id: str
    driver_id: str
    race_laps: int | None = Field(default=None, ge=3, le=100)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    constraints: StrategyConstraintsSchema = Field(
        default_factory=StrategyConstraintsSchema
    )
    pit_loss_s: float | None = Field(default=None, ge=8.0, le=60.0)
    tyre_degradation_scale: float = Field(default=1.0, ge=0.2, le=3.0)


class StrategyEvaluateRequest(Schema):
    """Cost one specific plan, optionally with the stops pinned."""

    circuit_id: str
    driver_id: str
    compounds: list[Compound] = Field(min_length=1, max_length=5)
    stop_laps: list[int] | None = None
    race_laps: int | None = Field(default=None, ge=3, le=100)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    pit_loss_s: float | None = Field(default=None, ge=8.0, le=60.0)

    @model_validator(mode="after")
    def _stops_match_compounds(self) -> "StrategyEvaluateRequest":
        if self.stop_laps is not None and len(self.stop_laps) != len(self.compounds) - 1:
            raise ValueError(
                f"{len(self.compounds)} compounds require "
                f"{len(self.compounds) - 1} stop laps, got {len(self.stop_laps)}"
            )
        return self


class StrategyAnalysisResponse(Schema):
    circuit_id: str
    driver_id: str
    race_laps: int
    strategies: list[StrategySchema]
    best_strategy_id: str | None
    pit_loss_s: float
    tyre_severity_index: float
    grip_sensitivity_s_per_grip: float
    assumptions: ModelAssumptions = Field(default=STRATEGY_ASSUMPTIONS)


class WhatIfScenarioSchema(Schema):
    name: str = Field(max_length=60)
    tyre_degradation_scale: float = Field(default=1.0, ge=0.2, le=3.0)
    pit_loss_delta_s: float = Field(default=0.0, ge=-15.0, le=25.0)
    safety_car_probability_delta: float = Field(default=0.0, ge=-0.9, le=0.9)
    track_temp_delta_c: float = Field(default=0.0, ge=-25.0, le=25.0)
    driver_pace_delta_s: float = Field(default=0.0, ge=-3.0, le=3.0)


class WhatIfRequest(Schema):
    circuit_id: str
    driver_id: str
    race_laps: int | None = Field(default=None, ge=3, le=100)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    constraints: StrategyConstraintsSchema = Field(
        default_factory=StrategyConstraintsSchema
    )
    scenarios: list[WhatIfScenarioSchema] = Field(min_length=1, max_length=6)
    n_simulations: int = Field(default=600, ge=50, le=10_000)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class ScenarioOutcome(Schema):
    scenario_name: str
    description: list[str]
    best_strategy_id: str
    best_strategy_label: str
    expected_race_time_s: float
    win_probability: float
    podium_probability: float
    points_probability: float
    expected_position: float
    delta_vs_baseline_s: float | None = None
    podium_delta_vs_baseline: float | None = None
    strategies: list[StrategySchema]


class WhatIfResponse(Schema):
    circuit_id: str
    driver_id: str
    race_laps: int
    baseline: ScenarioOutcome
    scenarios: list[ScenarioOutcome]
    assumptions: ModelAssumptions = Field(default=STRATEGY_ASSUMPTIONS)


class TyreProjectionRequest(Schema):
    circuit_id: str
    driver_id: str | None = None
    compound: Compound = "MEDIUM"
    current_age_laps: int = Field(default=0, ge=0, le=80)
    laps_ahead: int = Field(default=5, ge=1, le=40)
    track_temp_c: float = Field(default=38.0, ge=-5.0, le=65.0)
    fuel_kg: float = Field(default=50.0, ge=0.0, le=120.0)


class TyreProjectionResponse(Schema):
    compound: str
    circuit_id: str
    current_age_laps: float
    projected_age_laps: float
    current_grip_fraction: float
    projected_grip_fraction: float
    current_deficit_s: float
    projected_deficit_s: float
    additional_loss_s: float
    degradation_rate_s_per_lap: float
    usable_life_laps: float
    condition: str
    confidence: float
    breakdown: dict[str, float]
    assumptions: ModelAssumptions
