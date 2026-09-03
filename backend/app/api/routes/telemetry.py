"""Telemetry endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ...data.entrants import DRIVERS_BY_ID
from ...schemas.telemetry import (
    TelemetryComparisonSchema,
    TelemetryLapSchema,
    delta_payload,
    telemetry_payload,
)
from ...telemetry.synthesizer import compare_laps, generate_lap

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


def _not_found(resource: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={
            "code": "TELEMETRY_NOT_AVAILABLE",
            "message": message,
            "resource": resource,
            "hint": "Check the circuit and driver ids, then retry.",
        },
    )


@router.get("/{circuit_id}/{driver_id}/{lap}", response_model=TelemetryLapSchema)
def get_telemetry(
    circuit_id: str,
    driver_id: str,
    lap: int,
    compound: str = Query(default="SOFT"),
    tyre_age: int = Query(default=0, ge=0, le=60),
    fuel_kg: float = Query(default=20.0, ge=0.0, le=120.0),
    use_drs: bool = Query(default=True),
    stride: int = Query(default=2, ge=1, le=8),
) -> TelemetryLapSchema:
    """
    Synthetic telemetry for one driver's lap.

    Deterministic: the same request always returns the same trace, which is
    what lets the telemetry view be reloaded and compared without the data
    shifting underneath the user.
    """
    if driver_id not in DRIVERS_BY_ID:
        raise _not_found(
            f"telemetry/{circuit_id}/{driver_id}/{lap}", f"Unknown driver {driver_id!r}"
        )
    try:
        solved = generate_lap(
            circuit_id,
            driver_id,
            lap_number=lap,
            compound=compound,
            tyre_age_laps=tyre_age,
            fuel_kg=fuel_kg,
            use_drs=use_drs,
        )
    except KeyError as exc:
        raise _not_found(
            f"telemetry/{circuit_id}/{driver_id}/{lap}", f"Unknown circuit {circuit_id!r}"
        ) from exc
    return telemetry_payload(solved, stride=stride)


@router.get("/{circuit_id}/compare", response_model=TelemetryComparisonSchema)
def compare(
    circuit_id: str,
    driver_a: str = Query(...),
    driver_b: str = Query(...),
    lap: int = Query(default=1, ge=1),
    compound_a: str = Query(default="SOFT"),
    compound_b: str = Query(default="SOFT"),
    tyre_age_a: int = Query(default=0, ge=0, le=60),
    tyre_age_b: int = Query(default=0, ge=0, le=60),
    fuel_kg: float = Query(default=20.0, ge=0.0, le=120.0),
    stride: int = Query(default=2, ge=1, le=8),
) -> TelemetryComparisonSchema:
    """
    Two laps plus the delta trace between them.

    The delta is the difference in elapsed time at every point on the lap; its
    gradient is where time is actually changing hands, which is what the UI
    shades on the circuit map.
    """
    for driver_id in (driver_a, driver_b):
        if driver_id not in DRIVERS_BY_ID:
            raise _not_found(
                f"telemetry/{circuit_id}/compare", f"Unknown driver {driver_id!r}"
            )
    if driver_a == driver_b:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_COMPARISON",
                "message": "Cannot compare a driver against themselves",
                "resource": f"telemetry/{circuit_id}/compare",
                "hint": "Choose two different drivers.",
            },
        )

    try:
        lap_a = generate_lap(
            circuit_id,
            driver_a,
            lap_number=lap,
            compound=compound_a,
            tyre_age_laps=tyre_age_a,
            fuel_kg=fuel_kg,
        )
        lap_b = generate_lap(
            circuit_id,
            driver_b,
            lap_number=lap,
            compound=compound_b,
            tyre_age_laps=tyre_age_b,
            fuel_kg=fuel_kg,
        )
    except KeyError as exc:
        raise _not_found(
            f"telemetry/{circuit_id}/compare", f"Unknown circuit {circuit_id!r}"
        ) from exc

    delta = compare_laps(lap_a, lap_b)
    payload_a = telemetry_payload(lap_a, stride=stride)
    payload_b = telemetry_payload(lap_b, stride=stride)
    delta_schema = delta_payload(delta, driver_a, driver_b, circuit_id, stride=stride)

    # Fill the per-sector absolute times now that both laps are known.
    for i, sector in enumerate(delta_schema.sectors):
        sector.driver_a_s = round(payload_a.sector_times_s[i], 3)
        sector.driver_b_s = round(payload_b.sector_times_s[i], 3)

    return TelemetryComparisonSchema(
        lap_a=payload_a, lap_b=payload_b, delta=delta_schema
    )
