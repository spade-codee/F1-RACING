"""
Synthetic telemetry generation.

SYNTHETIC DATA. Every channel here is derived from the quasi-steady-state lap
solution, not measured. That is the important property: speed, throttle, brake,
gear, RPM and steering are all *consistent with each other* because they come
from one solved speed profile and one vehicle model, rather than being drawn
independently from plausible-looking distributions.

The derivation chain is:

    geometry (curvature)  ->  QSS solver  ->  speed(s), a_long(s), a_lat(s)
                                          ->  throttle/brake from demanded vs
                                              available acceleration
                                          ->  gear from speed via the ratio set
                                          ->  RPM from gear and speed
                                          ->  steering from curvature and
                                              wheelbase (Ackermann)

A driver-specific lap adds three physically-motivated perturbations on top:
line variation, brake-point variation and throttle-application variation. Those
are stochastic, seeded, and applied to the *inputs* of the model rather than to
its outputs, so the resulting trace stays self-consistent.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..data.circuits.loader import LoadedCircuit, _build_vehicle, load_circuit
from ..data.entrants import DRIVERS_BY_ID, Driver, TEAMS_BY_ID
from ..models.laptime import LapSolution, solve_lap

# Wheelbase used for the Ackermann steering estimate. Regulation minimum for
# this class of car is 3600 mm; the exact value only scales the steering
# channel, which is reported in degrees at the wheel.
WHEELBASE_M = 3.60
STEERING_RATIO = 9.5  # steering wheel degrees per degree of road-wheel angle
TYRE_ROLLING_RADIUS_M = 0.3600  # rear, at speed


@dataclass
class TelemetryLap:
    """
    One lap of synthetic telemetry, sampled uniformly in distance.

    All arrays share the length of `distance_m`.
    """

    driver_id: str
    circuit_id: str
    lap_number: int
    compound: str
    tyre_age_laps: int
    distance_m: np.ndarray
    time_s: np.ndarray
    speed_kph: np.ndarray
    throttle_pct: np.ndarray
    brake_pct: np.ndarray
    gear: np.ndarray
    rpm: np.ndarray
    drs: np.ndarray
    steering_deg: np.ndarray
    lateral_g: np.ndarray
    longitudinal_g: np.ndarray
    lap_time_s: float
    sector_times_s: tuple[float, float, float]

    @property
    def n_samples(self) -> int:
        return int(self.distance_m.size)


def _gear_from_speed(
    speed_ms: np.ndarray, gear_ratios: tuple[float, ...], rpm_limit: float
) -> tuple[np.ndarray, np.ndarray]:
    """
    Assign a gear at every point, then compute engine speed.

    Engine RPM for a given gear:

        rpm = v / (2*pi*r) * ratio * 60

    Ratios are ordered tallest-RPM first (first gear), so RPM falls as the gear
    index rises. A driver holds the LOWEST gear that stays under the limiter,
    because that is the gear keeping the engine highest in its power band --
    picking the highest legal gear instead would short-shift the car into top
    gear from a standstill.

    A short median filter suppresses single-sample gear flapping around a shift
    point, which is what a real gearbox does through shift hysteresis.
    """
    v = np.maximum(speed_ms, 1.0)
    wheel_rps = v / (2.0 * np.pi * TYRE_ROLLING_RADIUS_M)
    # rpm[i, g] for every sample and every gear
    candidate_rpm = wheel_rps[:, None] * np.asarray(gear_ratios)[None, :] * 60.0

    usable = candidate_rpm <= rpm_limit
    # Lowest usable gear = first True along the gear axis. If none is usable the
    # car is above the top gear's limited speed, so hold top gear.
    gear_idx = np.where(
        usable.any(axis=1),
        np.argmax(usable, axis=1),
        usable.shape[1] - 1,
    )

    # Shift hysteresis: a 5-sample median removes single-point oscillation
    # without smearing genuine shifts, which span many samples at 4 m spacing.
    padded = np.pad(gear_idx, 2, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, 5)
    gear_idx = np.median(windows, axis=1).astype(int)

    rpm = candidate_rpm[np.arange(gear_idx.size), gear_idx]
    return gear_idx + 1, np.clip(rpm, 4500.0, rpm_limit)


def _steering_from_curvature(curvature: np.ndarray) -> np.ndarray:
    """
    Steering wheel angle from track curvature, via the Ackermann relation.

    For a bicycle model at low slip angle, road-wheel angle delta satisfies

        delta = atan(L * kappa)

    Multiplying by the steering ratio gives the angle at the wheel. This
    ignores tyre slip angle entirely, so it understates the real steering input
    at high lateral load -- a genuine limitation, but the channel is
    qualitatively correct and, importantly, its sign and shape line up exactly
    with the track map.
    """
    road_wheel_rad = np.arctan(WHEELBASE_M * curvature)
    return np.degrees(road_wheel_rad) * STEERING_RATIO


def _apply_driver_variation(
    curvature: np.ndarray, driver: Driver, rng: np.random.Generator
) -> np.ndarray:
    """
    Perturb the racing line to represent driver-to-driver variation.

    Applied as a smooth multiplicative field on curvature: a driver who takes a
    corner slightly wider carries a marginally smaller curvature and therefore
    a higher minimum speed, at the cost of a longer path. Because the
    perturbation goes into the *geometry* the solver consumes, the resulting
    speed, throttle and brake traces all move together the way a real
    alternative line does.

    The field is low-pass filtered (a random walk convolved with a wide
    Gaussian) so it varies over hundreds of metres, not sample to sample.
    """
    n = curvature.size
    # Amplitude scales with how far off the reference the driver is.
    amplitude = 0.012 + 0.030 * (1.0 - driver.pace_scale) * 100.0
    amplitude = float(np.clip(amplitude, 0.008, 0.055))

    noise = rng.standard_normal(n)
    # Circular Gaussian smoothing via FFT keeps the field periodic around the
    # lap, so there is no discontinuity at the start/finish line.
    sigma_samples = 28.0
    freqs = np.fft.rfftfreq(n)
    kernel = np.exp(-2.0 * (np.pi * sigma_samples * freqs) ** 2)
    smooth = np.fft.irfft(np.fft.rfft(noise) * kernel, n=n)
    if smooth.std() > 1e-9:
        smooth = smooth / smooth.std()

    return curvature * (1.0 + amplitude * smooth)


def generate_lap(
    circuit_id: str,
    driver_id: str,
    *,
    lap_number: int = 1,
    compound: str = "SOFT",
    tyre_age_laps: int = 0,
    fuel_kg: float = 20.0,
    air_temp_c: float = 24.0,
    track_temp_c: float = 38.0,
    grip_scale: float = 1.0,
    use_drs: bool = True,
    seed: int | None = None,
) -> TelemetryLap:
    """
    Generate one lap of synthetic telemetry for a driver at a circuit.

    Deterministic for a fixed `seed`: the same arguments always produce
    byte-identical arrays, which is what makes the telemetry view stable
    across page loads and the comparison view meaningful.
    """
    driver = DRIVERS_BY_ID.get(driver_id)
    if driver is None:
        raise KeyError(f"unknown driver: {driver_id!r}")
    team = TEAMS_BY_ID[driver.team_id]

    circuit = load_circuit(circuit_id)
    geometry = circuit.geometry

    # Seed derived from the request so a given (circuit, driver, lap) is stable.
    if seed is None:
        seed = abs(hash((circuit_id, driver_id, lap_number, compound))) % (2**31)
    rng = np.random.default_rng(seed)

    # Car in this team's specification.
    car = _build_vehicle(
        circuit.definition,
        fuel_kg=fuel_kg,
        air_temp_c=air_temp_c,
        grip_scale=grip_scale * driver.pace_scale,
    )
    car.params = car.params.with_power_scale(team.power_scale)

    # Driver line variation feeds the solver as perturbed curvature.
    perturbed = _apply_driver_variation(geometry.curvature, driver, rng)
    original_curvature = geometry.curvature
    try:
        geometry.curvature = perturbed
        solution: LapSolution = solve_lap(geometry, car, use_drs=use_drs)
    finally:
        geometry.curvature = original_curvature

    gear, rpm = _gear_from_speed(
        solution.speed_ms, car.params.gear_ratios, car.params.engine_rpm_limit
    )
    steering = _steering_from_curvature(perturbed)

    return TelemetryLap(
        driver_id=driver_id,
        circuit_id=circuit_id,
        lap_number=lap_number,
        compound=compound,
        tyre_age_laps=tyre_age_laps,
        distance_m=geometry.distance_m.copy(),
        time_s=solution.time_s,
        speed_kph=solution.speed_kph,
        throttle_pct=solution.throttle * 100.0,
        brake_pct=solution.brake * 100.0,
        gear=gear,
        rpm=rpm,
        drs=solution.drs_open.astype(int),
        steering_deg=steering,
        lateral_g=solution.lateral_g,
        longitudinal_g=solution.longitudinal_g,
        lap_time_s=solution.lap_time_s,
        sector_times_s=solution.sector_times_s,
    )


# --------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------


@dataclass
class DeltaTrace:
    """
    Time delta between two laps as a function of distance.

    `delta_s[i]` is (driver A elapsed time) - (driver B elapsed time) at
    distance i. Negative means A is ahead. This is the standard "delta trace"
    used in timing screens, and its *gradient* is where time is actually being
    gained or lost -- which is what the UI shades.
    """

    distance_m: np.ndarray
    delta_s: np.ndarray
    gain_rate_s_per_km: np.ndarray
    total_delta_s: float
    sector_deltas_s: tuple[float, float, float]
    biggest_gain_m: float
    biggest_loss_m: float


def compare_laps(lap_a: TelemetryLap, lap_b: TelemetryLap) -> DeltaTrace:
    """
    Compute the delta trace between two laps on the same circuit.

    Both laps are sampled on the same distance grid (they come from the same
    geometry), so this is a direct subtraction of elapsed times. The gradient
    is smoothed over a 100 m window before being reported as a gain rate,
    because the raw derivative of two independently-solved profiles is noisy
    at the sample level and would imply precision the model does not have.
    """
    if lap_a.circuit_id != lap_b.circuit_id:
        raise ValueError("cannot compare laps from different circuits")

    distance = lap_a.distance_m
    delta = lap_a.time_s - np.interp(distance, lap_b.distance_m, lap_b.time_s)

    ds = float(distance[1] - distance[0]) if distance.size > 1 else 1.0
    window = max(3, int(round(100.0 / ds)) | 1)
    kernel = np.ones(window) / window
    smooth_delta = np.convolve(np.pad(delta, window // 2, mode="edge"), kernel, mode="valid")
    gain_rate = np.gradient(smooth_delta, ds) * 1000.0  # s per km

    a1, a2, a3 = lap_a.sector_times_s
    b1, b2, b3 = lap_b.sector_times_s

    return DeltaTrace(
        distance_m=distance,
        delta_s=delta,
        gain_rate_s_per_km=gain_rate,
        total_delta_s=lap_a.lap_time_s - lap_b.lap_time_s,
        sector_deltas_s=(a1 - b1, a2 - b2, a3 - b3),
        biggest_gain_m=float(distance[int(np.argmin(gain_rate))]),
        biggest_loss_m=float(distance[int(np.argmax(gain_rate))]),
    )
