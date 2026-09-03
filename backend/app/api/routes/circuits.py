"""Circuit endpoints."""

from __future__ import annotations

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from ...data.circuits.definitions import ALL_CIRCUITS
from ...data.circuits.loader import list_circuits, load_circuit, solve_lap_for
from ...schemas.circuit import (
    CircuitDetailSchema,
    CircuitSummarySchema,
    circuit_detail,
    circuit_summary,
)
from ...schemas.common import Schema

router = APIRouter(prefix="/circuits", tags=["circuits"])


class ValidationRow(Schema):
    circuit_id: str
    circuit_name: str
    modelled_qualifying_s: float
    published_lap_record_s: float | None
    lap_record_holder: str | None
    lap_record_year: int | None
    relative_error: float | None
    note: str


class ValidationReport(Schema):
    """
    Model validation against published lap records.

    Surfaced through the API deliberately. A simulation platform that cannot
    show how far its model sits from reality is asking to be taken on trust,
    and the residuals are informative in their own right: they indicate which
    circuit's authored geometry is least faithful.
    """

    rows: list[ValidationRow]
    rms_relative_error: float
    mean_bias: float
    grip_calibration: float
    method: str


class ElevationPoint(Schema):
    distance_m: float
    elevation_m: float
    gradient_pct: float


@router.get("", response_model=list[CircuitSummarySchema])
def get_circuits() -> list[CircuitSummarySchema]:
    """Every circuit in the library, with model-derived characteristics."""
    return [circuit_summary(c) for c in list_circuits()]


@router.get("/validation", response_model=ValidationReport)
def get_validation() -> ValidationReport:
    """Compare every modelled qualifying lap against its published lap record."""
    rows: list[ValidationRow] = []
    errors: list[float] = []

    for definition in ALL_CIRCUITS:
        circuit = load_circuit(definition.id)
        modelled = circuit.qualifying_lap_time_s
        record = definition.lap_record_s
        error = (modelled - record) / record if record else None
        if error is not None:
            errors.append(error)

        if error is None:
            note = "No published lap record available for comparison."
        elif error < -0.06:
            note = (
                "Model is optimistic here: the authored geometry is smoother "
                "than the real circuit."
            )
        elif error > 0.03:
            note = (
                "Model is slower than the record. The record predates the "
                "current regulations, so it is not a like-for-like comparison."
            )
        else:
            note = (
                "Within expected range. A qualifying lap should sit a few "
                "percent inside a race lap record."
            )

        rows.append(
            ValidationRow(
                circuit_id=definition.id,
                circuit_name=definition.short_name,
                modelled_qualifying_s=round(modelled, 3),
                published_lap_record_s=record,
                lap_record_holder=definition.lap_record_holder,
                lap_record_year=definition.lap_record_year,
                relative_error=round(error, 5) if error is not None else None,
                note=note,
            )
        )

    from ...models.parameters import REFERENCE_CAR

    return ValidationReport(
        rows=rows,
        rms_relative_error=round(float(np.sqrt(np.mean(np.square(errors)))), 5),
        mean_bias=round(float(np.mean(errors)), 5),
        grip_calibration=REFERENCE_CAR.grip_calibration,
        method=(
            "Modelled qualifying lap (low fuel, DRS enabled, fresh soft tyre) "
            "against the published lap record. A single global grip calibration "
            "is fitted across the whole library; no per-circuit correction is "
            "applied, so the residuals reflect real differences in geometry "
            "fidelity."
        ),
    )


@router.get("/{circuit_id}", response_model=CircuitDetailSchema)
def get_circuit(
    circuit_id: str,
    stride: int = Query(
        default=2,
        ge=1,
        le=8,
        description="Downsample factor for the centreline. 1 = full 4 m resolution.",
    ),
) -> CircuitDetailSchema:
    """Full circuit intelligence: geometry, corners, DRS zones, solved lap."""
    try:
        circuit = load_circuit(circuit_id)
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
    return circuit_detail(circuit, stride=stride)


@router.get("/{circuit_id}/elevation", response_model=list[ElevationPoint])
def get_elevation(circuit_id: str, stride: int = Query(default=4, ge=1, le=16)):
    """Elevation profile along the lap, with local gradient."""
    try:
        circuit = load_circuit(circuit_id)
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "CIRCUIT_NOT_FOUND"})

    g = circuit.geometry
    gradient = np.gradient(g.elevation_m, g.sample_spacing_m) * 100.0
    idx = np.arange(0, g.n_samples, stride)
    return [
        ElevationPoint(
            distance_m=round(float(g.distance_m[i]), 1),
            elevation_m=round(float(g.elevation_m[i]), 2),
            gradient_pct=round(float(gradient[i]), 2),
        )
        for i in idx
    ]


@router.get("/{circuit_id}/lap")
def get_reference_lap(
    circuit_id: str,
    fuel_kg: float = Query(default=55.0, ge=0.0, le=120.0),
    grip_scale: float = Query(default=1.0, ge=0.5, le=1.2),
    use_drs: bool = Query(default=False),
    stride: int = Query(default=2, ge=1, le=8),
):
    """
    Solve a lap under arbitrary conditions.

    Exposed so the UI can show what changing fuel load or grip does to the
    speed profile, rather than only serving one canned reference lap.
    """
    try:
        solution = solve_lap_for(
            circuit_id, fuel_kg=fuel_kg, grip_scale=grip_scale, use_drs=use_drs
        )
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "CIRCUIT_NOT_FOUND"})

    idx = np.arange(0, solution.distance_m.size, stride)
    return {
        "circuit_id": circuit_id,
        "lap_time_s": round(solution.lap_time_s, 3),
        "sector_times_s": [round(t, 3) for t in solution.sector_times_s],
        "top_speed_kph": round(solution.top_speed_kph, 1),
        "min_speed_kph": round(solution.min_speed_kph, 1),
        "average_speed_kph": round(solution.average_speed_kph, 1),
        "distance_m": [round(float(v), 1) for v in solution.distance_m[idx]],
        "speed_kph": [round(float(v), 1) for v in solution.speed_kph[idx]],
        "throttle": [round(float(v) * 100, 1) for v in solution.throttle[idx]],
        "brake": [round(float(v) * 100, 1) for v in solution.brake[idx]],
        "lateral_g": [round(float(v), 2) for v in solution.lateral_g[idx]],
        "longitudinal_g": [round(float(v), 2) for v in solution.longitudinal_g[idx]],
        "conditions": {"fuel_kg": fuel_kg, "grip_scale": grip_scale, "drs": use_drs},
        "provenance": "MODEL_OUTPUT",
    }
