"""
Tests for the physical models.

These are the tests that matter most: if the vehicle, tyre or lap-time model
is wrong, every downstream number is wrong and the platform is decoration.
The assertions here are mostly about *invariants and directions* rather than
exact values -- a model whose constants are estimates should not be pinned to
four decimal places, but it absolutely must be monotonic in the right
direction and internally consistent.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from app.data.circuits.definitions import ALL_CIRCUITS
from app.data.circuits.loader import load_circuit
from app.models.laptime import (
    fuel_effect_s_per_kg,
    grip_sensitivity_s_per_grip,
    solve_lap,
)
from app.models.parameters import (
    REFERENCE_CAR,
    TYRE_COMPOUNDS,
    air_density,
)
from app.models.track import build_geometry, normalise_to_length
from app.models.tyre import TyreModel, confidence_from_extrapolation
from app.models.vehicle import VehicleModel


# --------------------------------------------------------------------------
# Environment
# --------------------------------------------------------------------------


def test_air_density_falls_with_altitude():
    """Thinner air at altitude is the whole reason the model carries altitude."""
    assert air_density(0.0, 25.0) > air_density(2200.0, 25.0)


def test_air_density_falls_with_temperature():
    assert air_density(0.0, 10.0) > air_density(0.0, 40.0)


# --------------------------------------------------------------------------
# Track geometry
# --------------------------------------------------------------------------


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_geometry_matches_published_length(definition):
    """Straight normalisation must reproduce the published lap distance."""
    circuit = load_circuit(definition.id)
    assert circuit.geometry.length_m == pytest.approx(
        definition.published_length_m, abs=1.0
    )


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_geometry_closes(definition):
    """
    The lap must return to its start.

    The closure correction guarantees this exactly; the test guards against a
    regression that would leave a visible gap in the track map.
    """
    geometry = load_circuit(definition.id).geometry
    gap = math.hypot(
        geometry.x_m[-1] - geometry.x_m[0], geometry.y_m[-1] - geometry.y_m[0]
    )
    # The last sample is one spacing short of the line, so allow that plus slack.
    assert gap < geometry.sample_spacing_m * 2


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_lap_ends_at_the_height_it_started(definition):
    """Otherwise the finish line is a cliff: 40 m at Spa before this was fixed."""
    elevation = load_circuit(definition.id).geometry.elevation_m
    steepest = np.abs(np.diff(elevation)).max()
    assert abs(elevation[0] - elevation[-1]) <= steepest + 1e-9


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_turning_number_is_topologically_valid(definition):
    """
    A closed planar curve turns through a whole number of revolutions.

    Every circuit is a single clockwise loop (-360 degrees) except Suzuka,
    whose figure-of-eight crossover gives it a turning number of zero.
    """
    total = definition.authored_turn_deg
    assert total == pytest.approx(0.0 if definition.id == "suzuka" else -360.0, abs=1.0)


def test_normalise_to_length_preserves_corner_geometry():
    """Radii and angles must survive normalisation untouched -- they are physics."""
    definition = ALL_CIRCUITS[0]
    scaled = normalise_to_length(definition.spine, 7000.0)
    original_arcs = [s for s in definition.spine if s.kind == "ARC"]
    scaled_arcs = [s for s in scaled if s.kind == "ARC"]
    assert len(original_arcs) == len(scaled_arcs)
    for before, after in zip(original_arcs, scaled_arcs):
        assert before.radius_m == after.radius_m
        assert before.angle_deg == after.angle_deg


def test_normalise_to_length_refuses_to_shrink_corners():
    """If the arcs alone exceed the target, the spine is returned untouched."""
    definition = ALL_CIRCUITS[0]
    unchanged = normalise_to_length(definition.spine, 10.0)
    assert list(unchanged) == list(definition.spine)


# --------------------------------------------------------------------------
# Vehicle model
# --------------------------------------------------------------------------


def _reference_model(fuel_kg: float = 0.0, grip_scale: float = 1.0) -> VehicleModel:
    return VehicleModel(REFERENCE_CAR, fuel_mass_kg=fuel_kg, grip_scale=grip_scale)


def test_downforce_grows_with_square_of_speed():
    """F_down = 0.5 rho ClA v^2 -- doubling speed must quadruple downforce."""
    model = _reference_model()
    low = float(model.downforce(np.array([40.0]))[0])
    high = float(model.downforce(np.array([80.0]))[0])
    assert high / low == pytest.approx(4.0, rel=1e-6)


def test_corner_speed_rises_with_radius():
    """
    A wider corner must be quicker, up to the point where it stops being a
    corner at all.

    Radii are kept inside the grip-limited regime deliberately. Above roughly
    130 m this car generates downforce faster than the corner demands load, so
    the closed form returns the straight-line ceiling for every wider radius --
    correct physics, but it makes strict monotonicity the wrong assertion.
    See `test_downforce_makes_fast_corners_aerodynamically_unlimited`.
    """
    model = _reference_model()
    curvatures = np.array([1 / 25.0, 1 / 45.0, 1 / 70.0, 1 / 100.0])
    speeds = model.corner_speed_limit(curvatures)
    assert np.all(np.diff(speeds) > 0)
    assert np.all(speeds < REFERENCE_CAR.max_speed_ms)


def test_straight_line_is_speed_limited_not_grip_limited():
    """Zero curvature must return the configured ceiling, not a NaN or zero."""
    model = _reference_model()
    speed = float(model.corner_speed_limit(np.array([0.0]))[0])
    assert speed == pytest.approx(REFERENCE_CAR.max_speed_ms)


def test_downforce_makes_fast_corners_aerodynamically_unlimited():
    """
    The closed-form corner speed has a branch where downforce outgrows demand.

    That branch is real physics for this class of car, and the test pins it:
    a very large radius must hit the speed ceiling rather than a grip limit.
    """
    model = _reference_model()
    assert float(model.corner_speed_limit(np.array([1 / 5000.0]))[0]) == pytest.approx(
        REFERENCE_CAR.max_speed_ms
    )


def test_heavier_car_corners_slower():
    light = _reference_model(fuel_kg=0.0)
    heavy = _reference_model(fuel_kg=110.0)
    curvature = np.array([1 / 100.0])
    assert float(light.corner_speed_limit(curvature)[0]) > float(
        heavy.corner_speed_limit(curvature)[0]
    )


def test_friction_ellipse_reduces_longitudinal_capability():
    """Using lateral grip must leave less for braking and traction."""
    model = _reference_model()
    speed = np.array([60.0])
    straight = float(
        model.available_longitudinal(speed, np.array([0.0]), braking=False)[0]
    )
    cornering = float(
        model.available_longitudinal(speed, np.array([1 / 120.0]), braking=False)[0]
    )
    assert cornering < straight


def test_top_speed_is_drag_limited_and_plausible():
    model = _reference_model()
    top = model.top_speed()
    assert 80.0 < top < 105.0  # 288-378 km/h
    # Opening DRS must raise it.
    assert model.top_speed(drs_open=True) > top


def test_effective_curvature_is_never_below_local_curvature():
    """
    The transient window takes a running maximum, so it can only ever make a
    point harder, never easier. If this inverted it would silently make the
    car faster than the steady-state limit.
    """
    model = _reference_model()
    geometry = load_circuit("silverstone").geometry
    effective = model.effective_curvature(geometry.curvature, geometry.sample_spacing_m)
    assert np.all(effective >= np.abs(geometry.curvature) - 1e-12)


# --------------------------------------------------------------------------
# Lap-time model
# --------------------------------------------------------------------------


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_lap_solution_is_self_consistent(definition):
    """
    Lap time must equal the integral of ds/v over the solved profile.

    This catches the whole class of bugs where the reported time and the
    reported speed trace drift apart.
    """
    circuit = load_circuit(definition.id)
    lap = circuit.reference_lap
    ds = circuit.geometry.sample_spacing_m
    integrated = float(np.sum(ds / lap.speed_ms))
    assert lap.lap_time_s == pytest.approx(integrated, rel=0.02)


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_sector_times_sum_to_lap_time(definition):
    lap = load_circuit(definition.id).reference_lap
    assert sum(lap.sector_times_s) == pytest.approx(lap.lap_time_s, rel=1e-6)


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_lap_times_are_physically_plausible(definition):
    """Guard band, not a pin: a solver bug usually produces absurd values."""
    circuit = load_circuit(definition.id)
    assert 55.0 < circuit.reference_lap.lap_time_s < 180.0
    assert 200.0 < circuit.reference_lap.top_speed_kph < 400.0
    assert 40.0 < circuit.reference_lap.min_speed_kph < 200.0


def test_lap_time_is_deterministic():
    """The solver has no randomness; two solves must be bit-identical."""
    circuit = load_circuit("monza")
    model = VehicleModel(REFERENCE_CAR.at_downforce_level(0.1), fuel_mass_kg=50.0)
    first = solve_lap(circuit.geometry, model)
    second = solve_lap(circuit.geometry, model)
    assert first.lap_time_s == second.lap_time_s
    assert np.array_equal(first.speed_ms, second.speed_ms)


def test_more_grip_is_faster():
    circuit = load_circuit("silverstone")
    slow = solve_lap(
        circuit.geometry, VehicleModel(REFERENCE_CAR, grip_scale=0.9), convergence_passes=1
    )
    fast = solve_lap(
        circuit.geometry, VehicleModel(REFERENCE_CAR, grip_scale=1.0), convergence_passes=1
    )
    assert fast.lap_time_s < slow.lap_time_s


def test_more_fuel_is_slower():
    circuit = load_circuit("silverstone")
    light = solve_lap(
        circuit.geometry, VehicleModel(REFERENCE_CAR, fuel_mass_kg=5.0), convergence_passes=1
    )
    heavy = solve_lap(
        circuit.geometry, VehicleModel(REFERENCE_CAR, fuel_mass_kg=105.0), convergence_passes=1
    )
    assert heavy.lap_time_s > light.lap_time_s


def test_fuel_effect_coefficient_is_positive_and_plausible():
    """
    Around 0.02-0.04 s per kg is the accepted order for this class of car.

    The coefficient is derived by central difference on the lap-time model,
    so this test is really checking that the derivation is wired up correctly.
    """
    circuit = load_circuit("silverstone")
    model = VehicleModel(
        REFERENCE_CAR.at_downforce_level(0.58), fuel_mass_kg=55.0
    )
    coefficient = fuel_effect_s_per_kg(circuit.geometry, model)
    assert 0.010 < coefficient < 0.060


def test_grip_sensitivity_is_positive():
    """Losing grip must cost time, not gain it -- a sign error here is silent."""
    circuit = load_circuit("silverstone")
    model = VehicleModel(REFERENCE_CAR.at_downforce_level(0.58), fuel_mass_kg=55.0)
    assert grip_sensitivity_s_per_grip(circuit.geometry, model) > 0


def test_scalar_physics_matches_vector_model():
    """
    The solver's scalar fast path must agree exactly with the vector model.

    `_ScalarPhysics` exists purely for speed -- it is a hand transcription of
    `VehicleModel.available_longitudinal` with the constants hoisted out of the
    loop. That makes it exactly the kind of code that silently drifts from the
    model it duplicates, so it is pinned here across the full operating range.
    """
    from app.models.laptime import _ScalarPhysics

    model = VehicleModel(
        REFERENCE_CAR.at_downforce_level(0.6), fuel_mass_kg=40.0, grip_scale=0.98
    )
    physics = _ScalarPhysics(model)

    for speed in (12.0, 35.0, 60.0, 85.0, 100.0):
        for radius in (25.0, 60.0, 140.0, 400.0, 1e9):
            kappa = 1.0 / radius
            for drs in (False, True):
                expected = float(
                    model.available_longitudinal(
                        np.array([speed]), np.array([kappa]), braking=False, drs_open=drs
                    )[0]
                )
                assert physics.acceleration(speed, kappa, drs) == pytest.approx(
                    expected, rel=1e-9, abs=1e-9
                )

            expected_brake = float(
                model.available_longitudinal(
                    np.array([speed]), np.array([kappa]), braking=True
                )[0]
            )
            assert physics.deceleration(speed, kappa) == pytest.approx(
                expected_brake, rel=1e-9, abs=1e-9
            )


def test_throttle_and_brake_are_mutually_exclusive():
    """The pedal traces are inferred, so they must not both be applied."""
    lap = load_circuit("monza").reference_lap
    both = (lap.throttle > 0.02) & (lap.brake > 0.02)
    assert not both.any()


def test_monza_is_faster_in_a_straight_line_than_monaco():
    """
    A directional check on the aero trim model.

    Monza runs minimum downforce and must reach a higher top speed than
    Monaco's maximum-downforce configuration. If the drag polar were wired
    backwards this is what would catch it.
    """
    assert (
        load_circuit("monza").reference_lap.top_speed_kph
        > load_circuit("monaco").reference_lap.top_speed_kph
    )


def test_monaco_has_the_lowest_average_speed():
    averages = {
        definition.id: load_circuit(definition.id).reference_lap.average_speed_kph
        for definition in ALL_CIRCUITS
    }
    assert min(averages, key=averages.get) == "monaco"


# --------------------------------------------------------------------------
# Circuit characteristics
# --------------------------------------------------------------------------


@pytest.mark.parametrize("definition", ALL_CIRCUITS, ids=lambda d: d.id)
def test_characteristic_indices_are_normalised(definition):
    characteristics = load_circuit(definition.id).characteristics
    for field in (
        "full_throttle_fraction",
        "high_speed_fraction",
        "braking_energy_index",
        "tyre_energy_index",
        "downforce_demand",
        "overtaking_index",
    ):
        value = getattr(characteristics, field)
        assert 0.0 <= value <= 1.0, f"{definition.id}.{field} = {value}"


def test_monza_spends_the_least_distance_cornering():
    """
    Monza's authored geometry must be the least corner-dominated in the library.

    Note what this does NOT assert. Monza is the highest full-throttle circuit
    in reality (~78%), but this model puts it at ~68%, behind Spa at ~72%. The
    authored chicane radii are tighter than the real ones relative to their
    entry speeds, so the model spends longer accelerating out of them. That is
    a known fidelity gap in the geometry, recorded in docs/simulation-model.md
    rather than papered over by loosening this test until it passes.
    """
    shares = {}
    for definition in ALL_CIRCUITS:
        arc = sum(s.arc_length_m for s in definition.spine if s.kind == "ARC")
        straight = sum(s.length_m for s in definition.spine if s.kind == "STRAIGHT")
        shares[definition.id] = arc / (arc + straight)
    assert min(shares, key=shares.get) == "monza"


def test_monaco_has_the_lowest_full_throttle_share():
    """The maximum-downforce, lowest-speed circuit must be least throttle-bound."""
    shares = {
        definition.id: load_circuit(definition.id).characteristics.full_throttle_fraction
        for definition in ALL_CIRCUITS
    }
    assert min(shares, key=shares.get) == "monaco"


def test_monza_reaches_the_highest_top_speed():
    """The minimum-drag aero trim must produce the highest terminal velocity."""
    speeds = {
        definition.id: load_circuit(definition.id).reference_lap.top_speed_kph
        for definition in ALL_CIRCUITS
    }
    assert max(speeds, key=speeds.get) == "monza"


def test_corner_counts_are_consistent():
    for definition in ALL_CIRCUITS:
        characteristics = load_circuit(definition.id).characteristics
        assert (
            characteristics.slow_corners
            + characteristics.medium_corners
            + characteristics.fast_corners
            == characteristics.corner_count
        )


# --------------------------------------------------------------------------
# Tyre model
# --------------------------------------------------------------------------


def _tyre(compound: str = "MEDIUM", severity: float = 0.5, temp: float = 39.0):
    return TyreModel(TYRE_COMPOUNDS[compound], severity=severity, track_temp_c=temp)


def test_grip_decreases_with_age():
    """After warm-up, grip must fall monotonically. This is the core invariant."""
    tyre = _tyre()
    ages = np.arange(4, 45)
    grip = tyre.grip_fraction(ages)
    assert np.all(np.diff(grip) < 0)


def test_fresh_tyre_improves_through_warmup():
    """
    A new tyre is off-peak for a lap or two, so grip must *rise* early.

    This is a real effect the model reproduces rather than smooths away, and
    it is easy to break by reordering terms.
    """
    tyre = _tyre("HARD")  # the longest warm-up in the set
    assert float(tyre.grip_fraction(3.0)) > float(tyre.grip_fraction(0.0))


def test_softer_compounds_have_more_peak_grip_and_wear_faster():
    soft = TYRE_COMPOUNDS["SOFT"]
    medium = TYRE_COMPOUNDS["MEDIUM"]
    hard = TYRE_COMPOUNDS["HARD"]
    assert soft.peak_grip_scale > medium.peak_grip_scale > hard.peak_grip_scale
    assert soft.wear_rate_per_lap > medium.wear_rate_per_lap > hard.wear_rate_per_lap
    assert soft.nominal_life_laps < medium.nominal_life_laps < hard.nominal_life_laps


def test_grip_never_falls_below_the_model_floor():
    """Beyond the floor the model would be extrapolating into nonsense."""
    tyre = _tyre("SOFT")
    assert float(tyre.grip_fraction(200.0)) >= tyre.params.minimum_grip_fraction


def test_higher_severity_wears_faster():
    gentle = _tyre(severity=0.3)
    harsh = _tyre(severity=0.9)
    assert harsh.effective_wear_rate() > gentle.effective_wear_rate()


def test_more_fuel_wears_the_tyre_faster():
    tyre = _tyre()
    assert tyre.effective_wear_rate(100.0) > tyre.effective_wear_rate(0.0)


def test_temperature_away_from_optimum_costs_grip():
    optimal = _tyre(temp=TYRE_COMPOUNDS["MEDIUM"].optimal_track_temp_c)
    cold = _tyre(temp=TYRE_COMPOUNDS["MEDIUM"].optimal_track_temp_c - 20)
    hot = _tyre(temp=TYRE_COMPOUNDS["MEDIUM"].optimal_track_temp_c + 20)
    assert cold.temperature_loss() > optimal.temperature_loss()
    assert hot.temperature_loss() > optimal.temperature_loss()


def test_cliff_accelerates_degradation():
    """Past the cliff onset the quadratic term must dominate."""
    tyre = _tyre("SOFT")
    onset = TYRE_COMPOUNDS["SOFT"].cliff_onset_laps
    before = tyre.degradation_rate_s_per_lap(onset - 5, 30.0)
    after = tyre.degradation_rate_s_per_lap(onset + 10, 30.0)
    assert after > before * 1.5


def test_degradation_rate_matches_the_grip_curve():
    """
    The analytic derivative must agree with a finite difference of the curve.

    This is the test that keeps `degradation_rate_s_per_lap` honest: it is
    hand-differentiated, so it can silently drift from `grip_fraction`.
    """
    tyre = _tyre()
    sensitivity = 30.0
    age = 18.0
    h = 0.01
    numeric = (
        float(tyre.lap_time_delta_s(age + h, sensitivity))
        - float(tyre.lap_time_delta_s(age - h, sensitivity))
    ) / (2 * h)
    analytic = tyre.degradation_rate_s_per_lap(age, sensitivity)
    assert analytic == pytest.approx(numeric, rel=0.02)


def test_lap_time_delta_grows_with_age():
    tyre = _tyre()
    assert float(tyre.lap_time_delta_s(30, 30.0)) > float(tyre.lap_time_delta_s(5, 30.0))


def test_harder_compound_lasts_longer():
    soft = _tyre("SOFT").usable_life_laps()
    hard = _tyre("HARD").usable_life_laps()
    assert hard > soft


def test_confidence_decays_when_extrapolating():
    """A projection past the compound's nominal life must report less confidence."""
    inside = confidence_from_extrapolation(10, 33)
    edge = confidence_from_extrapolation(33, 33)
    beyond = confidence_from_extrapolation(50, 33)
    assert inside > edge > beyond
    assert 0.0 < beyond < 1.0


def test_projection_reports_its_own_working():
    tyre = _tyre()
    projection = tyre.projected_state(15, 5, 30.0, 50.0)
    assert projection["projected_age_laps"] == 20
    assert projection["projected_deficit_s"] > projection["current_deficit_s"]
    assert projection["additional_loss_s"] > 0
    assert projection["usable_life_laps"] > 0
