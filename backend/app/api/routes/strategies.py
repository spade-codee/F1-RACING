"""Strategy analysis, optimisation and what-if endpoints."""

from __future__ import annotations

from dataclasses import replace

from fastapi import APIRouter, HTTPException

from ...data.entrants import DRIVERS, DRIVERS_BY_ID
from ...models.parameters import TYRE_COMPOUNDS
from ...models.tyre import TyreModel, confidence_from_extrapolation
from ...schemas.common import ModelAssumptions
from ...schemas.strategy import (
    STRATEGY_ASSUMPTIONS,
    ScenarioOutcome,
    StrategyAnalyseRequest,
    StrategyAnalysisResponse,
    StrategyEvaluateRequest,
    StrategySchema,
    TyreProjectionRequest,
    TyreProjectionResponse,
    WhatIfRequest,
    WhatIfResponse,
)
from ...simulation.monte_carlo import MonteCarloEngine, StrategyPlan
from ...simulation.race_model import Conditions, RaceModel
from ...strategy.engine import StrategyConstraints, StrategyEngine, WhatIfScenario

router = APIRouter(prefix="/strategies", tags=["strategies"])


def _conditions(schema) -> Conditions:
    return Conditions(
        track_temp_c=schema.track_temp_c,
        air_temp_c=schema.air_temp_c,
        rain_probability=schema.rain_probability,
        humidity_pct=schema.humidity_pct,
        wind_kph=schema.wind_kph,
        is_wet=schema.is_wet,
    )


def _model(circuit_id: str, driver_id: str, conditions, race_laps, pit_loss_s=None) -> RaceModel:
    if driver_id not in DRIVERS_BY_ID:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "DRIVER_NOT_FOUND",
                "message": f"No driver with id {driver_id!r}",
                "resource": f"drivers/{driver_id}",
                "hint": "Call GET /api/drivers for the available ids.",
            },
        )
    try:
        return RaceModel(
            circuit_id,
            [d.id for d in DRIVERS],
            conditions=_conditions(conditions),
            race_laps=race_laps,
            pit_loss_s=pit_loss_s,
        )
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CIRCUIT_NOT_FOUND",
                "message": f"No circuit with id {circuit_id!r}",
                "resource": f"circuits/{circuit_id}",
                "hint": "Call GET /api/circuits for the available ids.",
            },
        )


def _constraints(schema) -> StrategyConstraints:
    return StrategyConstraints(
        min_stops=schema.min_stops,
        max_stops=schema.max_stops,
        min_stint_laps=schema.min_stint_laps,
        max_stint_laps=schema.max_stint_laps,
        allowed_compounds=tuple(schema.allowed_compounds),
        starting_compound=schema.starting_compound,
        require_two_compounds=schema.require_two_compounds,
    )


def _to_schema(strategy, best_cost: float) -> StrategySchema:
    payload = strategy.as_dict()
    payload["delta_to_best_s"] = round(strategy.relative_cost_s - best_cost, 3)
    return StrategySchema(**payload)


def _scale_degradation(model: RaceModel, scale: float) -> None:
    """
    Apply a degradation multiplier to every compound in this model.

    Mutates the model's tyre cache rather than the global compound table, so a
    what-if scenario cannot leak into another request. That isolation matters:
    the compound parameters are module-level singletons.
    """
    if scale == 1.0:
        return
    model._tyre_models.clear()
    original = model.tyre_model

    def scaled(compound: str, driver_id: str | None = None) -> TyreModel:
        tyre = original(compound, driver_id)
        params = replace(
            tyre.compound,
            wear_rate_per_lap=tyre.compound.wear_rate_per_lap * scale,
            cliff_rate_per_lap2=tyre.compound.cliff_rate_per_lap2 * scale,
        )
        return TyreModel(
            params, severity=tyre.severity, track_temp_c=tyre.track_temp_c
        )

    model.tyre_model = scaled  # type: ignore[method-assign]


@router.post("/analyze", response_model=StrategyAnalysisResponse)
def analyse(request: StrategyAnalyseRequest) -> StrategyAnalysisResponse:
    """
    Enumerate and rank every permitted strategy.

    The optimal stint split for each compound sequence is solved exactly by
    dynamic programming, so this is the true optimum of the deterministic
    model, not the best of a sample.
    """
    model = _model(
        request.circuit_id,
        request.driver_id,
        request.conditions,
        request.race_laps,
        request.pit_loss_s,
    )
    _scale_degradation(model, request.tyre_degradation_scale)

    engine = StrategyEngine(model, request.driver_id)
    strategies = engine.generate(_constraints(request.constraints))

    if not strategies:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "NO_FEASIBLE_STRATEGY",
                "message": (
                    f"No strategy satisfies the constraints over "
                    f"{model.race_laps} laps"
                ),
                "resource": "strategies/analyze",
                "hint": (
                    "Widen the stint length bounds or allow more stops. With "
                    f"{request.constraints.min_stops} stop(s) the stints must "
                    f"cover {model.race_laps} laps."
                ),
            },
        )

    best = strategies[0].relative_cost_s
    return StrategyAnalysisResponse(
        circuit_id=request.circuit_id,
        driver_id=request.driver_id,
        race_laps=model.race_laps,
        strategies=[_to_schema(s, best) for s in strategies],
        best_strategy_id=strategies[0].strategy_id,
        pit_loss_s=round(model.pit_loss_s, 2),
        tyre_severity_index=round(model.tyre_severity, 4),
        grip_sensitivity_s_per_grip=round(model.grip_sensitivity_s, 3),
    )


@router.post("/evaluate", response_model=StrategySchema)
def evaluate(request: StrategyEvaluateRequest) -> StrategySchema:
    """Cost one specific plan, optionally with the stop laps pinned."""
    model = _model(
        request.circuit_id,
        request.driver_id,
        request.conditions,
        request.race_laps,
        request.pit_loss_s,
    )
    engine = StrategyEngine(model, request.driver_id)

    if request.stop_laps:
        for lap in request.stop_laps:
            if not 1 <= lap < model.race_laps:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "INVALID_STRATEGY",
                        "message": f"Stop lap {lap} is outside 1..{model.race_laps - 1}",
                        "resource": "strategies/evaluate",
                        "hint": "Stops must fall strictly before the final lap.",
                    },
                )

    strategy = engine.evaluate(
        list(request.compounds), stop_laps=request.stop_laps
    )
    if not strategy.feasible:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_STRATEGY",
                "message": strategy.notes[0] if strategy.notes else "Infeasible strategy",
                "resource": "strategies/evaluate",
                "hint": "Adjust the compounds or stop laps.",
            },
        )
    return _to_schema(strategy, strategy.relative_cost_s)


@router.post("/what-if", response_model=WhatIfResponse)
def what_if(request: WhatIfRequest) -> WhatIfResponse:
    """
    Re-run strategy analysis and a Monte Carlo ensemble under perturbations.

    Each scenario rebuilds the model with its parameter changes applied, then
    re-optimises and re-simulates. Comparing outcomes against the baseline is
    the point: it shows *why* the optimal plan moves, not just that it did.
    """
    outcomes: list[ScenarioOutcome] = []
    baseline_outcome: ScenarioOutcome | None = None

    scenarios = [WhatIfScenario(name="Baseline")] + [
        WhatIfScenario(
            name=s.name,
            tyre_degradation_scale=s.tyre_degradation_scale,
            pit_loss_delta_s=s.pit_loss_delta_s,
            safety_car_probability_delta=s.safety_car_probability_delta,
            track_temp_delta_c=s.track_temp_delta_c,
            driver_pace_delta_s=s.driver_pace_delta_s,
        )
        for s in request.scenarios
    ]

    for index, scenario in enumerate(scenarios):
        conditions = request.conditions.model_copy(
            update={
                "track_temp_c": request.conditions.track_temp_c
                + scenario.track_temp_delta_c
            }
        )
        model = _model(
            request.circuit_id,
            request.driver_id,
            conditions,
            request.race_laps,
        )
        model.pit_loss_s = max(5.0, model.pit_loss_s + scenario.pit_loss_delta_s)
        _scale_degradation(model, scenario.tyre_degradation_scale)

        if scenario.driver_pace_delta_s:
            pace = model.pace[request.driver_id]
            pace.base_lap_time_s += scenario.driver_pace_delta_s

        engine = StrategyEngine(model, request.driver_id)
        strategies = engine.generate(_constraints(request.constraints))
        if not strategies:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "NO_FEASIBLE_STRATEGY",
                    "message": f"Scenario {scenario.name!r} has no feasible strategy",
                    "resource": "strategies/what-if",
                    "hint": "Widen the stint bounds or allow more stops.",
                },
            )

        best = strategies[0]
        sc_probability = float(
            min(
                0.95,
                max(
                    0.0,
                    model.circuit.definition.safety_car_probability
                    + scenario.safety_car_probability_delta,
                ),
            )
        )

        # Every driver runs their own optimal plan so the focus driver is
        # compared against a field that is also racing sensibly, not against
        # opponents frozen on a default strategy.
        plans: list[StrategyPlan] = []
        for driver in DRIVERS:
            if driver.id == request.driver_id:
                plans.append(best.to_plan(driver.id))
            else:
                rival = StrategyEngine(model, driver.id).generate(
                    _constraints(request.constraints)
                )
                plans.append(
                    rival[0].to_plan(driver.id) if rival else best.to_plan(driver.id)
                )

        ensemble = MonteCarloEngine(
            model, plans, seed=request.seed, safety_car_probability=sc_probability
        ).run(request.n_simulations)

        focus = request.driver_id
        best_cost = best.relative_cost_s
        outcome = ScenarioOutcome(
            scenario_name=scenario.name,
            description=scenario.describe(),
            best_strategy_id=best.strategy_id,
            best_strategy_label=best.label,
            expected_race_time_s=round(best.expected_race_time_s, 3),
            win_probability=round(ensemble.win_probability[focus], 4),
            podium_probability=round(ensemble.podium_probability[focus], 4),
            points_probability=round(ensemble.points_probability[focus], 4),
            expected_position=round(ensemble.expected_position[focus], 3),
            strategies=[_to_schema(s, best_cost) for s in strategies[:12]],
        )

        if index == 0:
            baseline_outcome = outcome
        else:
            assert baseline_outcome is not None
            outcome.delta_vs_baseline_s = round(
                outcome.expected_race_time_s - baseline_outcome.expected_race_time_s, 3
            )
            outcome.podium_delta_vs_baseline = round(
                outcome.podium_probability - baseline_outcome.podium_probability, 4
            )
            outcomes.append(outcome)

    assert baseline_outcome is not None
    return WhatIfResponse(
        circuit_id=request.circuit_id,
        driver_id=request.driver_id,
        race_laps=baseline_outcome.strategies[0].stints[-1].end_lap
        if baseline_outcome.strategies
        else 0,
        baseline=baseline_outcome,
        scenarios=outcomes,
    )


@router.post("/tyre-projection", response_model=TyreProjectionResponse)
def tyre_projection(request: TyreProjectionRequest) -> TyreProjectionResponse:
    """
    Project tyre condition forward, showing the model's working.

    Returns every term of the degradation law separately so the projection can
    be audited rather than taken on trust.
    """
    model = _model(
        request.circuit_id,
        request.driver_id or DRIVERS[0].id,
        type(
            "C",
            (),
            {
                "track_temp_c": request.track_temp_c,
                "air_temp_c": 24.0,
                "rain_probability": 0.0,
                "humidity_pct": 55.0,
                "wind_kph": 8.0,
                "is_wet": False,
            },
        )(),
        None,
    )

    tyre = model.tyre_model(request.compound, request.driver_id)
    projection = tyre.projected_state(
        request.current_age_laps,
        request.laps_ahead,
        model.grip_sensitivity_s,
        request.fuel_kg,
    )
    state = tyre.state(request.current_age_laps, request.fuel_kg)
    compound_params = TYRE_COMPOUNDS[request.compound]

    return TyreProjectionResponse(
        compound=request.compound,
        circuit_id=request.circuit_id,
        current_age_laps=projection["current_age_laps"],
        projected_age_laps=projection["projected_age_laps"],
        current_grip_fraction=round(projection["current_grip_fraction"], 4),
        projected_grip_fraction=round(projection["projected_grip_fraction"], 4),
        current_deficit_s=round(projection["current_deficit_s"], 3),
        projected_deficit_s=round(projection["projected_deficit_s"], 3),
        additional_loss_s=round(projection["additional_loss_s"], 3),
        degradation_rate_s_per_lap=round(projection["degradation_rate_s_per_lap"], 4),
        usable_life_laps=round(projection["usable_life_laps"], 1),
        condition=projection["condition"],
        confidence=round(
            confidence_from_extrapolation(
                projection["projected_age_laps"], compound_params.nominal_life_laps
            ),
            3,
        ),
        breakdown={
            "warmup_deficit": round(state.warmup_deficit, 5),
            "linear_wear": round(state.linear_loss, 5),
            "cliff": round(state.cliff_loss, 5),
            "temperature": round(state.temperature_loss, 5),
            "compound_offset": round(1.0 - compound_params.peak_grip_scale, 5),
            "grip_sensitivity_s_per_grip": round(model.grip_sensitivity_s, 3),
            "severity_multiplier": round(tyre.severity_multiplier, 4),
            "effective_wear_rate_per_lap": round(
                tyre.effective_wear_rate(request.fuel_kg), 6
            ),
        },
        assumptions=ModelAssumptions(
            model_name="Parameterised tyre degradation model",
            provenance="ESTIMATED",
            assumptions=[
                "Grip loss is warm-up plus linear wear plus a quadratic cliff "
                "plus a temperature penalty.",
                "Lap time is derived by multiplying grip loss by the circuit's "
                "grip sensitivity, which itself comes from the lap-time model.",
                "Circuit severity scales the wear rate super-linearly.",
            ],
            limitations=[
                "Coefficients are hand-authored estimates, not fitted to "
                "measured tyre data, and do not represent any manufacturer's "
                "product.",
                "The temperature penalty is symmetric; real tyres degrade far "
                "faster when overheating than when cold.",
                "Confidence falls once the projection extrapolates past the "
                "compound's nominal life, where the cliff term dominates.",
            ],
        ),
    )
