"""Telemetry schemas."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from pydantic import Field

from .common import ModelAssumptions, Schema

if TYPE_CHECKING:  # pragma: no cover
    from ..telemetry.synthesizer import DeltaTrace, TelemetryLap

TELEMETRY_ASSUMPTIONS = ModelAssumptions(
    model_name="Synthetic telemetry from the quasi-steady-state lap model",
    provenance="SIMULATED",
    assumptions=[
        "All channels derive from one solved speed profile, so they are "
        "mutually consistent by construction.",
        "Throttle and brake are inferred from demanded versus available "
        "acceleration, not authored independently.",
        "Gear comes from the speed trace through a fixed ratio set; RPM "
        "follows from gear and speed.",
        "Steering is the Ackermann angle for the track's curvature, ignoring "
        "tyre slip angle.",
        "Driver-to-driver variation is applied to the racing line, so speed, "
        "throttle and brake move together the way an alternative line does.",
    ],
    limitations=[
        "This is not measured data. No real car produced these numbers.",
        "Steering understates real inputs at high lateral load because slip "
        "angle is not modelled.",
        "No transient effects: no brake or tyre temperature, no ERS "
        "deployment strategy, no engine mapping.",
    ],
)


class TelemetryChannel(Schema):
    """One named channel, downsampled onto the shared distance grid."""

    name: str
    unit: str
    values: list[float]
    min: float
    max: float


class TelemetryLapSchema(Schema):
    driver_id: str
    driver_code: str
    circuit_id: str
    lap_number: int
    compound: str
    tyre_age_laps: int
    lap_time_s: float
    sector_times_s: tuple[float, float, float]
    distance_m: list[float]
    time_s: list[float]
    speed_kph: list[float]
    throttle_pct: list[float]
    brake_pct: list[float]
    gear: list[int]
    rpm: list[float]
    drs: list[int]
    steering_deg: list[float]
    lateral_g: list[float]
    longitudinal_g: list[float]
    top_speed_kph: float
    min_speed_kph: float
    average_speed_kph: float
    full_throttle_pct: float
    braking_pct: float
    assumptions: ModelAssumptions = Field(default=TELEMETRY_ASSUMPTIONS)


class SectorComparison(Schema):
    sector: int
    driver_a_s: float
    driver_b_s: float
    delta_s: float


class DeltaTraceSchema(Schema):
    driver_a_id: str
    driver_b_id: str
    circuit_id: str
    distance_m: list[float]
    delta_s: list[float]
    gain_rate_s_per_km: list[float]
    total_delta_s: float
    sectors: list[SectorComparison]
    biggest_gain_m: float
    biggest_loss_m: float
    biggest_gain_corner: str | None
    biggest_loss_corner: str | None


class TelemetryComparisonSchema(Schema):
    lap_a: TelemetryLapSchema
    lap_b: TelemetryLapSchema
    delta: DeltaTraceSchema


# --------------------------------------------------------------------------


def _round_list(values: np.ndarray, digits: int = 2) -> list[float]:
    return [round(float(v), digits) for v in values]


def telemetry_payload(lap: "TelemetryLap", stride: int = 2) -> TelemetryLapSchema:
    """
    Convert a solved lap into its transport representation.

    `stride` downsamples for the wire. At 4 m native spacing a stride of 2
    gives 8 m resolution, which is finer than a browser can distinguish on a
    speed trace and roughly halves the payload.
    """
    from ..data.entrants import DRIVERS_BY_ID

    idx = np.arange(0, lap.n_samples, stride)
    driver = DRIVERS_BY_ID[lap.driver_id]

    return TelemetryLapSchema(
        driver_id=lap.driver_id,
        driver_code=driver.code,
        circuit_id=lap.circuit_id,
        lap_number=lap.lap_number,
        compound=lap.compound,
        tyre_age_laps=lap.tyre_age_laps,
        lap_time_s=round(lap.lap_time_s, 3),
        sector_times_s=tuple(round(t, 3) for t in lap.sector_times_s),  # type: ignore[arg-type]
        distance_m=_round_list(lap.distance_m[idx], 1),
        time_s=_round_list(lap.time_s[idx], 3),
        speed_kph=_round_list(lap.speed_kph[idx], 1),
        throttle_pct=_round_list(lap.throttle_pct[idx], 1),
        brake_pct=_round_list(lap.brake_pct[idx], 1),
        gear=[int(g) for g in lap.gear[idx]],
        rpm=_round_list(lap.rpm[idx], 0),
        drs=[int(d) for d in lap.drs[idx]],
        steering_deg=_round_list(lap.steering_deg[idx], 1),
        lateral_g=_round_list(lap.lateral_g[idx], 2),
        longitudinal_g=_round_list(lap.longitudinal_g[idx], 2),
        top_speed_kph=round(float(lap.speed_kph.max()), 1),
        min_speed_kph=round(float(lap.speed_kph.min()), 1),
        average_speed_kph=round(
            float(lap.distance_m[-1] / lap.lap_time_s * 3.6), 1
        ),
        full_throttle_pct=round(float((lap.throttle_pct > 95).mean() * 100.0), 1),
        braking_pct=round(float((lap.brake_pct > 5).mean() * 100.0), 1),
    )


def delta_payload(
    delta: "DeltaTrace",
    driver_a_id: str,
    driver_b_id: str,
    circuit_id: str,
    stride: int = 2,
) -> DeltaTraceSchema:
    from ..data.circuits.loader import load_circuit

    circuit = load_circuit(circuit_id)
    idx = np.arange(0, delta.distance_m.size, stride)

    gain_corner = circuit.geometry.nearest_corner(delta.biggest_gain_m)
    loss_corner = circuit.geometry.nearest_corner(delta.biggest_loss_m)

    return DeltaTraceSchema(
        driver_a_id=driver_a_id,
        driver_b_id=driver_b_id,
        circuit_id=circuit_id,
        distance_m=_round_list(delta.distance_m[idx], 1),
        delta_s=_round_list(delta.delta_s[idx], 4),
        gain_rate_s_per_km=_round_list(delta.gain_rate_s_per_km[idx], 4),
        total_delta_s=round(delta.total_delta_s, 3),
        sectors=[
            SectorComparison(
                sector=i + 1,
                driver_a_s=0.0,
                driver_b_s=0.0,
                delta_s=round(d, 3),
            )
            for i, d in enumerate(delta.sector_deltas_s)
        ],
        biggest_gain_m=round(delta.biggest_gain_m, 1),
        biggest_loss_m=round(delta.biggest_loss_m, 1),
        biggest_gain_corner=gain_corner.name if gain_corner else None,
        biggest_loss_corner=loss_corner.name if loss_corner else None,
    )
