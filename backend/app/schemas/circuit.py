"""Circuit schemas and converters."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from pydantic import Field

from .common import ModelAssumptions, Schema

if TYPE_CHECKING:  # pragma: no cover
    from ..data.circuits.loader import LoadedCircuit


class CornerSchema(Schema):
    number: int
    name: str
    entry_distance_m: float
    apex_distance_m: float
    exit_distance_m: float
    radius_m: float
    angle_deg: float
    direction: str
    kind: str
    apex_speed_kph: float = Field(description="MODEL OUTPUT: solved minimum speed")
    entry_speed_kph: float
    exit_speed_kph: float
    sector: int


class DrsZoneSchema(Schema):
    name: str
    start_m: float
    end_m: float
    detection_m: float | None = None
    length_m: float


class TrackPointSchema(Schema):
    """One sample of the circuit centreline, with the channels the map draws."""

    d: float  # distance along the lap, metres
    x: float
    y: float
    speed: float  # km/h
    throttle: float  # 0-100
    brake: float  # 0-100
    lateral_g: float
    curvature: float
    elevation: float
    sector: int
    drs: int


class CircuitCharacteristicsSchema(Schema):
    full_throttle_fraction: float
    high_speed_fraction: float
    braking_energy_index: float
    tyre_energy_index: float
    downforce_demand: float
    overtaking_index: float
    corner_count: int
    slow_corners: int
    medium_corners: int
    fast_corners: int
    elevation_range_m: float


class CircuitSummarySchema(Schema):
    id: str
    name: str
    short_name: str
    country: str
    country_code: str
    locality: str
    length_m: float
    corner_count: int
    race_laps: int
    direction: str
    downforce_level: float
    lap_record_s: float | None
    lap_record_holder: str | None
    lap_record_year: int | None
    modelled_qualifying_lap_s: float
    characteristics: CircuitCharacteristicsSchema
    safety_car_probability: float
    pit_lane_loss_s: float
    overtaking_difficulty: float


class CircuitDetailSchema(CircuitSummarySchema):
    altitude_m: float
    sector_boundaries_m: tuple[float, float]
    pit_entry_m: float
    pit_exit_m: float
    pit_lane_length_m: float
    corners: list[CornerSchema]
    drs_zones: list[DrsZoneSchema]
    track: list[TrackPointSchema]
    bounds: tuple[float, float, float, float]
    grip_sensitivity_s_per_grip: float
    fuel_effect_s_per_kg: float
    reference_lap_time_s: float
    reference_sector_times_s: tuple[float, float, float]
    top_speed_kph: float
    min_speed_kph: float
    average_speed_kph: float
    notes: str
    assumptions: ModelAssumptions


# --------------------------------------------------------------------------
# Converters
# --------------------------------------------------------------------------


def _characteristics(circuit: "LoadedCircuit") -> CircuitCharacteristicsSchema:
    c = circuit.characteristics
    return CircuitCharacteristicsSchema(
        full_throttle_fraction=round(c.full_throttle_fraction, 4),
        high_speed_fraction=round(c.high_speed_fraction, 4),
        braking_energy_index=round(c.braking_energy_index, 4),
        tyre_energy_index=round(c.tyre_energy_index, 4),
        downforce_demand=round(c.downforce_demand, 4),
        overtaking_index=round(c.overtaking_index, 4),
        corner_count=c.corner_count,
        slow_corners=c.slow_corners,
        medium_corners=c.medium_corners,
        fast_corners=c.fast_corners,
        elevation_range_m=round(c.elevation_range_m, 1),
    )


def circuit_summary(circuit: "LoadedCircuit") -> CircuitSummarySchema:
    d = circuit.definition
    return CircuitSummarySchema(
        id=d.id,
        name=d.name,
        short_name=d.short_name,
        country=d.country,
        country_code=d.country_code,
        locality=d.locality,
        length_m=round(circuit.geometry.length_m, 1),
        corner_count=d.published_corner_count,
        race_laps=d.race_laps,
        direction=d.direction,
        downforce_level=d.downforce_level,
        lap_record_s=d.lap_record_s,
        lap_record_holder=d.lap_record_holder,
        lap_record_year=d.lap_record_year,
        modelled_qualifying_lap_s=round(circuit.qualifying_lap_time_s, 3),
        characteristics=_characteristics(circuit),
        safety_car_probability=d.safety_car_probability,
        pit_lane_loss_s=d.pit_lane_loss_s,
        overtaking_difficulty=d.overtaking_difficulty,
    )


def _track_points(circuit: "LoadedCircuit", stride: int = 1) -> list[TrackPointSchema]:
    """
    Downsample the centreline for transport.

    The solver runs at 4 m spacing (about 1500 points for Silverstone), which
    is more than a browser needs to draw a smooth path. A stride of 2 halves
    the payload with no visible difference at any realistic zoom level; the
    corner apex speeds are computed from the full-resolution solution before
    this downsampling, so no precision is lost where it matters.
    """
    g = circuit.geometry
    lap = circuit.reference_lap
    sectors = g.sector_of(g.distance_m)
    drs = g.in_drs_zone(g.distance_m).astype(int)

    idx = np.arange(0, g.n_samples, stride)
    return [
        TrackPointSchema(
            d=round(float(g.distance_m[i]), 1),
            x=round(float(g.x_m[i]), 2),
            y=round(float(g.y_m[i]), 2),
            speed=round(float(lap.speed_kph[i]), 1),
            throttle=round(float(lap.throttle[i] * 100.0), 1),
            brake=round(float(lap.brake[i] * 100.0), 1),
            lateral_g=round(float(lap.lateral_g[i]), 2),
            curvature=round(float(g.curvature[i]), 6),
            elevation=round(float(g.elevation_m[i]), 2),
            sector=int(sectors[i]),
            drs=int(drs[i]),
        )
        for i in idx
    ]


def _corners(circuit: "LoadedCircuit") -> list[CornerSchema]:
    g = circuit.geometry
    lap = circuit.reference_lap

    def speed_at(distance: float) -> float:
        return float(np.interp(distance, g.distance_m, lap.speed_kph))

    corners: list[CornerSchema] = []
    for corner in g.corners:
        # Apex speed is the true minimum over the corner's arc, not the speed
        # at the geometric mid-point: on a long radius the two differ.
        mask = (g.distance_m >= corner.entry_distance_m) & (
            g.distance_m <= corner.exit_distance_m
        )
        apex_speed = float(lap.speed_kph[mask].min()) if mask.any() else speed_at(
            corner.apex_distance_m
        )
        corners.append(
            CornerSchema(
                number=corner.number,
                name=corner.name,
                entry_distance_m=round(corner.entry_distance_m, 1),
                apex_distance_m=round(corner.apex_distance_m, 1),
                exit_distance_m=round(corner.exit_distance_m, 1),
                radius_m=corner.radius_m,
                angle_deg=corner.angle_deg,
                direction=corner.direction,
                kind=corner.kind,
                apex_speed_kph=round(apex_speed, 1),
                entry_speed_kph=round(speed_at(corner.entry_distance_m), 1),
                exit_speed_kph=round(speed_at(corner.exit_distance_m), 1),
                sector=int(g.sector_of(corner.apex_distance_m)),
            )
        )
    return corners


def circuit_detail(circuit: "LoadedCircuit", stride: int = 2) -> CircuitDetailSchema:
    d = circuit.definition
    g = circuit.geometry
    lap = circuit.reference_lap
    summary = circuit_summary(circuit)

    return CircuitDetailSchema(
        **summary.model_dump(),
        altitude_m=d.altitude_m,
        sector_boundaries_m=(
            round(g.sector_boundaries_m[0], 1),
            round(g.sector_boundaries_m[1], 1),
        ),
        pit_entry_m=round(g.pit_entry_m, 1),
        pit_exit_m=round(g.pit_exit_m, 1),
        pit_lane_length_m=g.pit_lane_length_m,
        corners=_corners(circuit),
        drs_zones=[
            DrsZoneSchema(
                name=z.name,
                start_m=round(z.start_m, 1),
                end_m=round(z.end_m, 1),
                detection_m=round(z.detection_m, 1) if z.detection_m else None,
                length_m=round(z.end_m - z.start_m, 1),
            )
            for z in g.drs_zones
        ],
        track=_track_points(circuit, stride=stride),
        bounds=tuple(round(v, 2) for v in g.bounds()),  # type: ignore[arg-type]
        grip_sensitivity_s_per_grip=round(circuit.grip_sensitivity_s, 4),
        fuel_effect_s_per_kg=round(circuit.fuel_effect_s_per_kg, 5),
        reference_lap_time_s=round(lap.lap_time_s, 3),
        reference_sector_times_s=tuple(round(t, 3) for t in lap.sector_times_s),  # type: ignore[arg-type]
        top_speed_kph=round(lap.top_speed_kph, 1),
        min_speed_kph=round(lap.min_speed_kph, 1),
        average_speed_kph=round(lap.average_speed_kph, 1),
        notes=d.notes,
        assumptions=ModelAssumptions(
            model_name="Quasi-steady-state lap-time model on approximate geometry",
            provenance="MODEL_OUTPUT",
            assumptions=[
                "Circuit geometry is an approximation authored from public layout "
                "information, not a survey.",
                "Lap distance and corner count match published figures; radii and "
                "arc angles do not.",
                "The car is a point mass with aerodynamic downforce and drag, a "
                "power-limited drivetrain and a friction-limited tyre.",
                "The reference lap is driven on the geometric centreline, at half "
                "fuel, without DRS.",
                "Combined braking and cornering follows a friction ellipse.",
            ],
            limitations=[
                "No transient load transfer, so braking and traction out of slow "
                "corners are slightly optimistic.",
                "No racing line optimisation: a real line is shorter through "
                "corners and would be faster.",
                "Elevation is carried in the geometry but only weakly coupled to "
                "the vehicle model.",
            ],
            parameters={
                "downforce_level": d.downforce_level,
                "altitude_m": d.altitude_m,
                "sample_spacing_m": round(g.sample_spacing_m, 2),
                "samples": g.n_samples,
            },
        ),
    )
