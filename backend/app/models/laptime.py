"""
Quasi-steady-state (QSS) lap-time solver.

This is the model that turns geometry plus a car into a lap time, and it is
the single source of truth for every derived performance number in the
platform: sector times, speed traces, the fuel-effect coefficient, the tyre
grip-to-lap-time sensitivity, and the per-circuit characteristic indices.

Method
------
The classic three-pass QSS algorithm. The car is assumed to be in steady state
at every point on the track -- no transients, no time dependence -- so the
speed profile can be solved directly in the distance domain.

  1. LIMIT PASS
     For every sample i, compute the steady-state cornering speed from
     curvature (VehicleModel.corner_speed_limit). This is the speed the car
     could hold *if* it arrived there already at that speed.

  2. BACKWARD PASS (braking)
     Walk the lap backwards. The car can be no faster at i than it can be
     while still slowing to the limit at i+1:

         v_i^2 = v_{i+1}^2 + 2 * a_brake(v, kappa) * ds

     a_brake comes from the friction ellipse, so braking capability is
     correctly reduced while the car is still turning.

  3. FORWARD PASS (traction)
     Walk the lap forwards under the same integration, using the acceleration
     available at full throttle after drag and lateral grip usage:

         v_i^2 = v_{i-1}^2 + 2 * a_accel(v, kappa) * ds

  4. The achievable speed is the pointwise minimum of the three profiles, and

         t = sum(ds / v)

Because acceleration depends on the speed being solved for, each step uses a
short fixed-point iteration (two evaluations is enough at ds = 4 m; the speed
change over one sample is small enough that it converges immediately).

Limitations
-----------
* No transient load transfer, so the model brakes and accelerates slightly
  too optimistically out of slow corners.
* No driver model: it assumes a perfect, repeatable lap on the geometric
  centreline. A racing line would be shorter through the corners and
  meaningfully faster.
* Elevation is carried in the geometry but only weakly coupled here (via the
  gravity component along the track), because the authored elevation profiles
  are approximations.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .parameters import GRAVITY
from .track import TrackGeometry
from .vehicle import VehicleModel


@dataclass
class LapSolution:
    """
    Full distance-domain solution for one lap.

    Every array is aligned with `TrackGeometry.distance_m`.
    """

    distance_m: np.ndarray
    speed_ms: np.ndarray
    time_s: np.ndarray  # cumulative elapsed time at each sample
    longitudinal_g: np.ndarray
    lateral_g: np.ndarray
    throttle: np.ndarray  # 0-1
    brake: np.ndarray  # 0-1
    drs_open: np.ndarray  # bool
    lap_time_s: float
    sector_times_s: tuple[float, float, float]

    @property
    def speed_kph(self) -> np.ndarray:
        return self.speed_ms * 3.6

    @property
    def top_speed_kph(self) -> float:
        return float(self.speed_ms.max() * 3.6)

    @property
    def min_speed_kph(self) -> float:
        return float(self.speed_ms.min() * 3.6)

    @property
    def average_speed_kph(self) -> float:
        total_distance = float(self.distance_m[-1] - self.distance_m[0])
        return (total_distance / self.lap_time_s) * 3.6 if self.lap_time_s > 0 else 0.0

    def time_at_distance(self, distance_m: float) -> float:
        return float(np.interp(distance_m, self.distance_m, self.time_s))

    def distance_at_time(self, t_s: float) -> float:
        return float(np.interp(t_s, self.time_s, self.distance_m))


class _ScalarPhysics:
    """
    Scalar fast path for the integration loops.

    The forward and backward passes evaluate the force model once per sample
    per fixed-point iteration -- roughly twelve thousand times per lap. Routing
    each of those through the vectorised `VehicleModel` methods means building
    two one-element NumPy arrays and running a full ufunc dispatch to multiply
    a handful of floats, which costs about fifty microseconds a call and
    dominates the entire solve.

    This class hoists every constant out of the loop and evaluates the same
    equations in plain Python floats. It is a transcription of
    `VehicleModel.available_longitudinal`, not a different model -- the two are
    pinned together by `test_scalar_physics_matches_vector_model`.
    """

    __slots__ = (
        "mass",
        "weight",
        "mu_lat",
        "mu_long",
        "exponent",
        "half_rho_cla",
        "half_rho_cda",
        "half_rho_cla_drs",
        "half_rho_cda_drs",
        "power",
        "brake_ceiling",
    )

    def __init__(self, model: VehicleModel) -> None:
        params = model.params
        self.mass = model.mass_kg
        self.weight = model.weight_n
        self.mu_lat = model.mu_lat
        self.mu_long = model.mu_long
        self.exponent = params.friction_ellipse_exponent

        half_rho = 0.5 * model.rho
        self.half_rho_cla = half_rho * params.downforce_area_m2
        self.half_rho_cda = half_rho * params.drag_area_m2
        self.half_rho_cla_drs = self.half_rho_cla * (1.0 - params.drs_downforce_loss)
        self.half_rho_cda_drs = self.half_rho_cda * (1.0 - params.drs_drag_reduction)

        self.power = (
            params.peak_power_w
            * params.drivetrain_efficiency
            * params.power_deployment_fraction
        )
        self.brake_ceiling = params.max_brake_deceleration_g * GRAVITY

    def acceleration(self, v: float, kappa: float, drs: bool) -> float:
        """Net forward acceleration at full throttle, after drag and cornering."""
        v = v if v > 1.0 else 1.0
        v2 = v * v
        cla = self.half_rho_cla_drs if drs else self.half_rho_cla
        cda = self.half_rho_cda_drs if drs else self.half_rho_cda

        normal = self.weight + cla * v2
        a_lat_max = self.mu_lat * normal / self.mass
        usage = (v2 * kappa) / a_lat_max if a_lat_max > 1e-9 else 1.0
        if usage > 1.0:
            usage = 1.0
        remaining = (1.0 - usage**self.exponent) ** (1.0 / self.exponent)

        traction = self.power / v
        grip_limit = self.mu_long * normal * 0.62
        if grip_limit < traction:
            traction = grip_limit

        return traction * remaining / self.mass - cda * v2 / self.mass

    def deceleration(self, v: float, kappa: float) -> float:
        """Braking deceleration, positive-valued. DRS is closed under braking."""
        v = v if v > 1.0 else 1.0
        v2 = v * v
        normal = self.weight + self.half_rho_cla * v2
        a_lat_max = self.mu_lat * normal / self.mass
        usage = (v2 * kappa) / a_lat_max if a_lat_max > 1e-9 else 1.0
        if usage > 1.0:
            usage = 1.0
        remaining = (1.0 - usage**self.exponent) ** (1.0 / self.exponent)

        tyre = self.mu_long * normal / self.mass
        aero = self.half_rho_cda * v2 / self.mass
        total = tyre * remaining + aero
        return total if total < self.brake_ceiling else self.brake_ceiling


def _integrate_forward(
    v_limit: np.ndarray,
    curvature: np.ndarray,
    drs: np.ndarray,
    ds: float,
    physics: _ScalarPhysics,
    v_start: float,
) -> np.ndarray:
    """Traction-limited forward integration of v^2 along the lap."""
    n = v_limit.size
    v = np.empty(n, dtype=float)
    limits = v_limit.tolist()
    kappas = np.abs(curvature).tolist()
    flags = drs.tolist()

    previous = min(v_start, limits[0])
    v[0] = previous
    two_ds = 2.0 * ds

    for i in range(1, n):
        kappa = kappas[i - 1]
        open_drs = bool(flags[i - 1])
        limit = limits[i]
        # Fixed-point: evaluate acceleration at the previous speed, step, then
        # re-evaluate at the midpoint of the step for a second-order estimate.
        estimate = previous
        for _ in range(2):
            a = physics.acceleration(0.5 * (previous + estimate), kappa, open_drs)
            v_sq = previous * previous + two_ds * a
            if v_sq < 1.0:
                v_sq = 1.0
            estimate = math.sqrt(v_sq)
            if estimate > limit:
                estimate = limit
        v[i] = estimate
        previous = estimate
    return v


def _integrate_backward(
    v_limit: np.ndarray,
    curvature: np.ndarray,
    ds: float,
    physics: _ScalarPhysics,
    v_end: float,
) -> np.ndarray:
    """Braking-limited backward integration of v^2 along the lap."""
    n = v_limit.size
    v = np.empty(n, dtype=float)
    limits = v_limit.tolist()
    kappas = np.abs(curvature).tolist()

    nxt = min(v_end, limits[-1])
    v[-1] = nxt
    two_ds = 2.0 * ds

    for i in range(n - 2, -1, -1):
        kappa = kappas[i + 1]
        limit = limits[i]
        estimate = nxt
        for _ in range(2):
            a = physics.deceleration(0.5 * (nxt + estimate), kappa)
            v_sq = nxt * nxt + two_ds * a
            if v_sq < 1.0:
                v_sq = 1.0
            estimate = math.sqrt(v_sq)
            if estimate > limit:
                estimate = limit
        v[i] = estimate
        nxt = estimate
    return v


def solve_lap(
    geometry: TrackGeometry,
    model: VehicleModel,
    *,
    use_drs: bool = False,
    convergence_passes: int = 2,
) -> LapSolution:
    """
    Solve the steady-state speed profile and lap time for one lap.

    A flying lap is periodic: the speed crossing the start/finish line must
    equal the speed arriving at it. `convergence_passes` re-runs the forward
    and backward passes with the previous solution's boundary speed, which
    converges in one or two iterations because the start/finish line sits on a
    straight for every circuit in the library.
    """
    ds = float(geometry.sample_spacing_m)
    curvature = geometry.curvature
    drs = geometry.in_drs_zone(geometry.distance_m) if use_drs else np.zeros(
        geometry.n_samples, dtype=bool
    )

    # The cornering ceiling uses transient-corrected curvature (the car cannot
    # snap between lateral limits); the acceleration passes use the true local
    # curvature, because the friction the tyre has left at a point depends on
    # what that point actually demands.
    v_limit = model.corner_speed_limit(model.effective_curvature(curvature, ds))

    # Seed the periodic boundary with the cornering limit at the line.
    physics = _ScalarPhysics(model)
    v_boundary = float(v_limit[0])
    v = v_limit
    for _ in range(max(1, convergence_passes)):
        v_fwd = _integrate_forward(v_limit, curvature, drs, ds, physics, v_boundary)
        v_bwd = _integrate_backward(v_limit, curvature, ds, physics, v_boundary)
        v = np.minimum(np.minimum(v_fwd, v_bwd), v_limit)
        v_boundary = float(v[-1])

    v = np.maximum(v, 5.0)  # numerical floor: the car is never stationary

    # Elapsed time by trapezoidal integration of ds/v.
    inv_v = 1.0 / v
    dt = ds * 0.5 * (inv_v + np.roll(inv_v, -1))
    dt[-1] = ds * inv_v[-1]
    time_s = np.concatenate(([0.0], np.cumsum(dt)[:-1]))
    lap_time = float(np.sum(dt))

    # Recover the acceleration actually used, from the solved profile.
    dv_ds = np.gradient(v, ds)
    a_long = v * dv_ds  # dv/dt = v * dv/ds
    a_lat = v**2 * np.abs(curvature)

    # Pedal traces are inferred from demanded vs available acceleration, which
    # is why they line up with the speed trace instead of being decorative.
    a_accel_max = np.maximum(
        model.available_longitudinal(v, curvature, braking=False, drs_open=drs), 0.05
    )
    a_brake_max = np.maximum(
        model.available_longitudinal(v, curvature, braking=True), 0.05
    )
    throttle = np.clip(a_long / a_accel_max, 0.0, 1.0)
    brake = np.clip(-a_long / a_brake_max, 0.0, 1.0)
    # Coasting (neither pedal) is rare; treat small positive demand as partial
    # throttle held to balance drag rather than as a lift.
    throttle = np.where(brake > 0.02, 0.0, np.maximum(throttle, 0.0))

    s1_end, s2_end = geometry.sector_boundaries_m
    t_s1 = float(np.interp(s1_end, geometry.distance_m, time_s))
    t_s2 = float(np.interp(s2_end, geometry.distance_m, time_s))
    sectors = (t_s1, t_s2 - t_s1, lap_time - t_s2)

    return LapSolution(
        distance_m=geometry.distance_m,
        speed_ms=v,
        time_s=time_s,
        longitudinal_g=a_long / GRAVITY,
        lateral_g=a_lat / GRAVITY,
        throttle=throttle,
        brake=brake,
        drs_open=drs,
        lap_time_s=lap_time,
        sector_times_s=sectors,
    )


# --------------------------------------------------------------------------
# Sensitivity coefficients -- derived, not assumed
# --------------------------------------------------------------------------


def fuel_effect_s_per_kg(
    geometry: TrackGeometry,
    model: VehicleModel,
    *,
    delta_kg: float = 10.0,
) -> float:
    """
    Lap-time sensitivity to fuel mass, in seconds per kilogram.

    Computed by central difference on the lap-time model rather than quoted as
    a rule-of-thumb constant: solve the lap at (fuel - delta/2) and
    (fuel + delta/2) and divide. This is why heavy-fuel and low-fuel laps in
    the race simulation are consistent with the physics that produced the
    circuit's reference lap time.
    """
    from copy import copy

    low = copy(model)
    low.fuel_mass_kg = max(0.0, model.fuel_mass_kg - 0.5 * delta_kg)
    high = copy(model)
    high.fuel_mass_kg = model.fuel_mass_kg + 0.5 * delta_kg

    t_low = solve_lap(geometry, low, convergence_passes=1).lap_time_s
    t_high = solve_lap(geometry, high, convergence_passes=1).lap_time_s
    return (t_high - t_low) / delta_kg


def grip_sensitivity_s_per_grip(
    geometry: TrackGeometry,
    model: VehicleModel,
    *,
    delta_fraction: float = 0.04,
) -> float:
    """
    Lap-time sensitivity to a fractional change in tyre grip, in seconds per
    unit of grip fraction.

    This is the bridge between the tyre model (which produces grip loss) and
    the strategy engine (which needs seconds per lap). A tyre that has lost 3%
    of its peak grip costs 0.03 * this coefficient seconds per lap.

    Evaluated by central difference for the same reason as the fuel effect: so
    the tyre model's output is expressed in the units the race model consumes,
    without an intermediate fudge factor.
    """
    from copy import copy

    low = copy(model)
    low.grip_scale = model.grip_scale * (1.0 - delta_fraction)
    high = copy(model)
    high.grip_scale = model.grip_scale * (1.0 + delta_fraction)

    t_low = solve_lap(geometry, high, convergence_passes=1).lap_time_s
    t_high = solve_lap(geometry, low, convergence_passes=1).lap_time_s
    # t_high corresponds to LOW grip: losing grip costs time.
    return (t_high - t_low) / (2.0 * delta_fraction)
