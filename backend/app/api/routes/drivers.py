"""Driver analytics endpoints."""

from __future__ import annotations

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from ...data.circuits.definitions import ALL_CIRCUITS
from ...data.entrants import DRIVERS, DRIVERS_BY_ID, TEAMS, teammate_of
from ...schemas.common import ModelAssumptions, Schema
from ...schemas.driver import (
    DriverDetailSchema,
    DriverSummarySchema,
    TeamSchema,
    driver_detail,
    driver_summary,
    team_schema,
)
from ...simulation.race_model import RaceModel

router = APIRouter(prefix="/drivers", tags=["drivers"])


class CircuitPace(Schema):
    circuit_id: str
    circuit_name: str
    modelled_lap_time_s: float
    delta_to_fastest_s: float
    rank: int
    field_size: int


class TeammateComparison(Schema):
    teammate_id: str
    teammate_name: str
    teammate_code: str
    circuit_id: str
    driver_lap_s: float
    teammate_lap_s: float
    delta_s: float
    verdict: str


class DriverAnalytics(Schema):
    """
    Model-derived driver analytics.

    Every figure here is computed by solving the lap-time model for this
    driver's coefficients, not sampled from invented statistics. That is why
    there is no "rating": the numbers are lap times and probabilities with
    units, and the coefficients that produce them are published alongside.
    """

    driver_id: str
    circuit_pace: list[CircuitPace]
    teammate: TeammateComparison | None
    average_rank: float
    best_circuit_id: str
    worst_circuit_id: str
    consistency_sigma_s: float
    expected_lap_range_s: float
    tyre_life_delta_pct: float
    wet_advantage_s: float
    assumptions: ModelAssumptions


@router.get("", response_model=list[DriverSummarySchema])
def get_drivers() -> list[DriverSummarySchema]:
    return [driver_summary(d) for d in DRIVERS]


@router.get("/teams", response_model=list[TeamSchema])
def get_teams() -> list[TeamSchema]:
    return [team_schema(t) for t in TEAMS]


@router.get("/{driver_id}", response_model=DriverDetailSchema)
def get_driver(driver_id: str) -> DriverDetailSchema:
    driver = DRIVERS_BY_ID.get(driver_id)
    if driver is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "DRIVER_NOT_FOUND",
                "message": f"No driver with id {driver_id!r}",
                "resource": f"drivers/{driver_id}",
                "hint": "Call GET /api/drivers for the available ids.",
            },
        )
    return driver_detail(driver)


@router.get("/{driver_id}/analytics", response_model=DriverAnalytics)
def get_driver_analytics(
    driver_id: str,
    circuit_id: str | None = Query(default=None, description="Circuit for the teammate comparison"),
) -> DriverAnalytics:
    """
    Solve this driver's pace at every circuit and rank against the field.

    This is genuinely computed: for each circuit the lap-time model is solved
    with this driver's grip scale and team car specification, then compared
    with every other entry. It is why a driver's relative standing changes
    between a corner-dominated circuit and a power-dominated one.
    """
    driver = DRIVERS_BY_ID.get(driver_id)
    if driver is None:
        raise HTTPException(status_code=404, detail={"code": "DRIVER_NOT_FOUND"})

    all_ids = [d.id for d in DRIVERS]
    pace_rows: list[CircuitPace] = []

    for definition in ALL_CIRCUITS:
        model = RaceModel(definition.id, all_ids)
        times = {d: model.pace[d].base_lap_time_s for d in all_ids}
        fastest = min(times.values())
        ordered = sorted(times.items(), key=lambda kv: kv[1])
        rank = next(i for i, (d, _) in enumerate(ordered, start=1) if d == driver_id)
        pace_rows.append(
            CircuitPace(
                circuit_id=definition.id,
                circuit_name=definition.short_name,
                modelled_lap_time_s=round(times[driver_id], 3),
                delta_to_fastest_s=round(times[driver_id] - fastest, 3),
                rank=rank,
                field_size=len(all_ids),
            )
        )

    mate = teammate_of(driver_id)
    comparison: TeammateComparison | None = None
    if mate is not None:
        target = circuit_id or ALL_CIRCUITS[0].id
        model = RaceModel(target, [driver_id, mate.id])
        a = model.pace[driver_id].base_lap_time_s
        b = model.pace[mate.id].base_lap_time_s
        delta = a - b
        comparison = TeammateComparison(
            teammate_id=mate.id,
            teammate_name=mate.name,
            teammate_code=mate.code,
            circuit_id=target,
            driver_lap_s=round(a, 3),
            teammate_lap_s=round(b, 3),
            delta_s=round(delta, 3),
            verdict=(
                f"{driver.code} is {abs(delta):.3f}s "
                f"{'faster' if delta < 0 else 'slower'} than {mate.code} "
                f"on modelled single-lap pace"
            ),
        )

    deltas = [row.delta_to_fastest_s for row in pace_rows]
    best = min(pace_rows, key=lambda r: r.delta_to_fastest_s)
    worst = max(pace_rows, key=lambda r: r.delta_to_fastest_s)

    return DriverAnalytics(
        driver_id=driver_id,
        circuit_pace=pace_rows,
        teammate=comparison,
        average_rank=round(float(np.mean([r.rank for r in pace_rows])), 2),
        best_circuit_id=best.circuit_id,
        worst_circuit_id=worst.circuit_id,
        consistency_sigma_s=driver.consistency_sigma_s,
        # 95% of laps fall within +/- 1.96 sigma, so the expected spread of a
        # driver's lap times over a stint is about 3.9 sigma wide.
        expected_lap_range_s=round(3.92 * driver.consistency_sigma_s, 3),
        tyre_life_delta_pct=round((1.0 / driver.tyre_management - 1.0) * 100.0, 1),
        wet_advantage_s=round((driver.wet_skill - 1.0) * 100.0, 2),
        assumptions=ModelAssumptions(
            model_name="Per-circuit lap-time solve using this driver's coefficients",
            provenance="MODEL_OUTPUT",
            assumptions=[
                "Pace is solved from the physical model at every circuit, not "
                "sampled from invented statistics.",
                "The car specification is the driver's team specification, so "
                "team and driver contributions are combined in these figures.",
                "Tyre life delta is the inverse of the driver's tyre management "
                "coefficient, expressed as a percentage of stint length.",
            ],
            limitations=[
                "Drivers here are fictional; these are not real performance "
                "figures for any competitor.",
                "Single-lap pace only. Racecraft, starts and tyre management "
                "affect race results but not this table.",
            ],
        ),
    )
