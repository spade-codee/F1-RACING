"""
Circuit loading and derived-characteristic computation.

Turns an authored `CircuitDefinition` into a fully resolved `LoadedCircuit`:
integrated geometry, a reference lap solution from the vehicle model, and the
characteristic indices the UI displays.

Everything here is cached, because integrating geometry and solving a lap is
the most expensive deterministic work in the system (order 50 ms per circuit)
and the result never changes for a given circuit + conditions.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from ...models.laptime import (
    LapSolution,
    fuel_effect_s_per_kg,
    grip_sensitivity_s_per_grip,
    solve_lap,
)
from ...models.parameters import REFERENCE_CAR, air_density
from ...models.track import (
    CircuitCharacteristics,
    TrackGeometry,
    build_geometry,
    classify_by_apex_speed,
    normalise_to_length,
)
from ...models.vehicle import VehicleModel
from .definitions import ALL_CIRCUITS, CIRCUITS_BY_ID, CircuitDefinition

# Reference conditions used for the circuit's published characteristics, so
# that circuits are compared like-for-like rather than at whatever conditions
# the user happens to have dialled in.
REFERENCE_TRACK_TEMP_C = 38.0
REFERENCE_AIR_TEMP_C = 24.0
REFERENCE_FUEL_KG = 55.0  # roughly half race distance


@dataclass
class LoadedCircuit:
    """A circuit resolved into geometry plus model-derived performance data."""

    definition: CircuitDefinition
    geometry: TrackGeometry
    reference_lap: LapSolution
    characteristics: CircuitCharacteristics
    grip_sensitivity_s: float
    fuel_effect_s_per_kg: float
    tyre_severity: float
    qualifying_lap_time_s: float

    @property
    def id(self) -> str:
        return self.definition.id

    @property
    def name(self) -> str:
        return self.definition.name


def _build_vehicle(
    definition: CircuitDefinition,
    *,
    fuel_kg: float,
    air_temp_c: float,
    grip_scale: float = 1.0,
) -> VehicleModel:
    """Car in the aero trim this circuit demands, at this circuit's altitude."""
    car = REFERENCE_CAR.at_downforce_level(definition.downforce_level)
    rho = air_density(definition.altitude_m, air_temp_c)
    return VehicleModel(
        car, air_density=rho, fuel_mass_kg=fuel_kg, grip_scale=grip_scale
    )


def _compute_characteristics(
    geometry: TrackGeometry, lap: LapSolution, definition: CircuitDefinition
) -> CircuitCharacteristics:
    """
    Derive the circuit fingerprint from the solved lap.

    Each index is a documented functional of the speed profile, normalised
    against reference bounds chosen to span the real calendar rather than just
    this five-circuit library. They are MODEL OUTPUT, not editorial ratings.
    """
    ds = geometry.sample_spacing_m
    total = geometry.length_m
    speed = lap.speed_ms

    # Share of the lap at effectively full throttle.
    full_throttle = float(np.sum(lap.throttle > 0.95) * ds / total)

    # Share of the lap above 250 km/h (69.4 m/s).
    high_speed = float(np.sum(speed > 69.4) * ds / total)

    # Braking energy: sum of kinetic energy shed in every braking event,
    # normalised by lap distance. Captures both how hard and how often.
    decel = np.minimum(lap.longitudinal_g, 0.0)
    braking_energy = float(np.sum(np.abs(decel) * speed**2) * ds / total)

    # Tyre energy: integral of lateral force over distance -- the quantity the
    # degradation model's severity term is meant to represent.
    lateral_force = lap.lateral_g * ds
    tyre_energy = float(np.sum(np.abs(lateral_force) * speed) / total)

    # Downforce demand: distance-weighted share of the lap spent above 2.5 g
    # lateral, which is where aerodynamic load rather than mechanical grip is
    # doing the work.
    downforce_demand = float(np.sum(lap.lateral_g > 2.5) * ds / total)

    # Overtaking: DRS zone length plus the availability of heavy braking zones,
    # discounted by the circuit's authored difficulty.
    drs_length = sum(z.end_m - z.start_m for z in geometry.drs_zones)
    heavy_braking_zones = int(np.sum(np.diff((lap.longitudinal_g < -2.0).astype(int)) > 0))
    overtaking_raw = 0.55 * (drs_length / total) * 3.0 + 0.45 * min(
        1.0, heavy_braking_zones / 8.0
    )
    overtaking = float(
        np.clip(overtaking_raw * (1.0 - definition.overtaking_difficulty), 0.0, 1.0)
    )

    corners = geometry.corners
    return CircuitCharacteristics(
        full_throttle_fraction=full_throttle,
        high_speed_fraction=high_speed,
        braking_energy_index=float(np.clip(braking_energy / 5200.0, 0.0, 1.0)),
        tyre_energy_index=float(np.clip(tyre_energy / 165.0, 0.0, 1.0)),
        downforce_demand=float(np.clip(downforce_demand / 0.35, 0.0, 1.0)),
        overtaking_index=overtaking,
        corner_count=len(corners),
        slow_corners=sum(1 for c in corners if c.kind == "SLOW"),
        medium_corners=sum(1 for c in corners if c.kind == "MEDIUM"),
        fast_corners=sum(1 for c in corners if c.kind in ("FAST", "KINK")),
        elevation_range_m=float(geometry.elevation_m.max() - geometry.elevation_m.min()),
    )


@lru_cache(maxsize=32)
def load_circuit(circuit_id: str) -> LoadedCircuit:
    """
    Resolve a circuit id into geometry plus model-derived performance data.

    Cached: the result depends only on the authored definition and the
    reference conditions, both of which are fixed at import time.
    """
    definition = CIRCUITS_BY_ID.get(circuit_id)
    if definition is None:
        raise KeyError(f"unknown circuit: {circuit_id!r}")

    spine = normalise_to_length(definition.spine, definition.published_length_m)
    geometry = build_geometry(
        definition.id,
        spine,
        sector_fractions=definition.sector_fractions,
        drs_zones=definition.drs_zones,
        pit_entry_fraction=definition.pit_entry_fraction,
        pit_exit_fraction=definition.pit_exit_fraction,
        pit_lane_length_m=definition.pit_lane_length_m,
        sample_spacing_m=4.0,
    )

    # Reference lap: half fuel, reference conditions, no DRS. Used for the
    # circuit's characteristic indices so circuits compare like-for-like.
    reference_model = _build_vehicle(
        definition, fuel_kg=REFERENCE_FUEL_KG, air_temp_c=REFERENCE_AIR_TEMP_C
    )
    reference_lap = solve_lap(geometry, reference_model, use_drs=False)

    # Reclassify corners now that the speed profile exists. Radius alone is a
    # poor classifier for a car with this much downforce; the speed actually
    # carried through the corner is what determines its character.
    geometry.corners = [
        replace(
            corner,
            kind=classify_by_apex_speed(
                float(
                    reference_lap.speed_kph[
                        (geometry.distance_m >= corner.entry_distance_m)
                        & (geometry.distance_m <= corner.exit_distance_m)
                    ].min()
                )
                if (
                    (geometry.distance_m >= corner.entry_distance_m)
                    & (geometry.distance_m <= corner.exit_distance_m)
                ).any()
                else float(
                    np.interp(
                        corner.apex_distance_m,
                        geometry.distance_m,
                        reference_lap.speed_kph,
                    )
                )
            ),
        )
        for corner in geometry.corners
    ]

    characteristics = _compute_characteristics(geometry, reference_lap, definition)

    grip_sensitivity = grip_sensitivity_s_per_grip(geometry, reference_model)
    fuel_effect = fuel_effect_s_per_kg(geometry, reference_model)

    # Qualifying reference: low fuel, DRS available, fresh soft tyre.
    quali_model = _build_vehicle(definition, fuel_kg=10.0, air_temp_c=REFERENCE_AIR_TEMP_C)
    quali_lap = solve_lap(geometry, quali_model, use_drs=True)

    return LoadedCircuit(
        definition=definition,
        geometry=geometry,
        reference_lap=reference_lap,
        characteristics=characteristics,
        grip_sensitivity_s=grip_sensitivity,
        fuel_effect_s_per_kg=fuel_effect,
        tyre_severity=characteristics.tyre_energy_index,
        qualifying_lap_time_s=quali_lap.lap_time_s,
    )


def list_circuits() -> list[LoadedCircuit]:
    """All circuits in the library, resolved."""
    return [load_circuit(c.id) for c in ALL_CIRCUITS]


def circuit_ids() -> list[str]:
    return [c.id for c in ALL_CIRCUITS]


def solve_lap_for(
    circuit_id: str,
    *,
    fuel_kg: float = REFERENCE_FUEL_KG,
    air_temp_c: float = REFERENCE_AIR_TEMP_C,
    grip_scale: float = 1.0,
    use_drs: bool = False,
    pace_scale: float = 1.0,
) -> LapSolution:
    """
    Solve a lap for arbitrary conditions.

    `pace_scale` below 1.0 represents a driver not extracting the full
    theoretical limit; it is applied as a grip reduction because that is the
    physically coherent way to slow the model down -- it reduces corner speeds
    and braking capability together, in the right proportion, rather than
    scaling the final lap time by a constant.
    """
    circuit = load_circuit(circuit_id)
    model = _build_vehicle(
        circuit.definition,
        fuel_kg=fuel_kg,
        air_temp_c=air_temp_c,
        grip_scale=grip_scale * pace_scale,
    )
    return solve_lap(circuit.geometry, model, use_drs=use_drs)
