"""
Simplified vehicle model -- forces, limits and the friction ellipse.

The car is a point mass with aerodynamic downforce and drag, a power-limited
drivetrain and a friction-limited tyre. That is enough to reproduce the shape
of a lap: where the car is grip-limited, where it is power-limited and where
it is drag-limited.

Deliberately NOT modelled: weight transfer, suspension kinematics, tyre slip
curves and relaxation, differential behaviour, transient aerodynamics, yaw
dynamics, brake-temperature effects, engine maps and ERS state of charge.
Each of those would change lap time by tenths; together they are the
difference between this model and a real vehicle dynamics simulation.

Sign conventions: all forces in newtons, speeds in m/s, accelerations in m/s^2,
distances in metres. Positive longitudinal acceleration is forward.
"""

from __future__ import annotations

import numpy as np

from .parameters import GRAVITY, VehicleParameters


class VehicleModel:
    """
    Force model for a single car configuration at a fixed air density.

    All methods are vectorised over speed so the lap-time solver can evaluate
    an entire track sample array in one call.
    """

    def __init__(
        self,
        params: VehicleParameters,
        *,
        air_density: float = 1.225,
        fuel_mass_kg: float = 0.0,
        grip_scale: float = 1.0,
    ) -> None:
        self.params = params
        self.rho = air_density
        self.fuel_mass_kg = fuel_mass_kg
        self.grip_scale = grip_scale

    # -- mass ---------------------------------------------------------------

    @property
    def mass_kg(self) -> float:
        return self.params.chassis_mass_kg + self.fuel_mass_kg

    @property
    def weight_n(self) -> float:
        return self.mass_kg * GRAVITY

    # -- aerodynamics -------------------------------------------------------

    def drag_force(self, speed: np.ndarray, drs_open: np.ndarray | bool = False) -> np.ndarray:
        """F_drag = 0.5 * rho * (C_d A) * v^2, reduced when DRS is open."""
        area = self.params.drag_area_m2 * (
            1.0 - self.params.drs_drag_reduction * np.asarray(drs_open, dtype=float)
        )
        return 0.5 * self.rho * area * np.asarray(speed, dtype=float) ** 2

    def downforce(self, speed: np.ndarray, drs_open: np.ndarray | bool = False) -> np.ndarray:
        """F_down = 0.5 * rho * (C_l A) * v^2, reduced when DRS is open."""
        area = self.params.downforce_area_m2 * (
            1.0 - self.params.drs_downforce_loss * np.asarray(drs_open, dtype=float)
        )
        return 0.5 * self.rho * area * np.asarray(speed, dtype=float) ** 2

    def normal_load(self, speed: np.ndarray, drs_open: np.ndarray | bool = False) -> np.ndarray:
        """Total vertical tyre load: static weight plus aerodynamic downforce."""
        return self.weight_n + self.downforce(speed, drs_open)

    # -- grip limits --------------------------------------------------------

    @property
    def mu_lat(self) -> float:
        return self.params.friction_lateral * self.grip_scale * self.params.grip_calibration

    @property
    def mu_long(self) -> float:
        return (
            self.params.friction_longitudinal * self.grip_scale * self.params.grip_calibration
        )

    def max_lateral_acceleration(
        self, speed: np.ndarray, drs_open: np.ndarray | bool = False
    ) -> np.ndarray:
        """a_lat_max = mu_y * N(v) / m -- grows with speed because of downforce."""
        return self.mu_lat * self.normal_load(speed, drs_open) / self.mass_kg

    def effective_curvature(
        self, curvature: np.ndarray, sample_spacing_m: float
    ) -> np.ndarray:
        """
        Curvature the car is actually limited by, after the load-build delay.

        A quasi-steady-state solver assumes the car can go from zero lateral
        acceleration to its full limit instantaneously. It cannot: the platform
        has to roll onto its outside tyres, the aerodynamic load has to settle
        and the driver has to commit. That takes a few tenths of a second,
        during which the car is limited by grip it has not yet fully built.

        Rather than integrating a transient model, this applies the standard
        engineering approximation: over a window corresponding to the load-build
        time constant, the car is limited by the *tightest* curvature within
        that window. A car cannot be at the limit of a 200 m radius and then, a
        car length later, at the limit of a 40 m radius.

            window = transient_time_constant * reference_speed

        The differential effect is the point. An isolated corner at the end of a
        long straight barely changes -- there is nothing tight nearby. A rapid
        left-right-left sequence is penalised heavily, because every point in it
        sits within a window of something tighter. That is exactly the real
        difference between a power circuit and a direction-change circuit, and
        it emerges here rather than being asserted.
        """
        kappa = np.abs(np.asarray(curvature, dtype=float))
        window_m = (
            self.params.transient_time_constant_s * self.params.transient_reference_speed_ms
        )
        half = max(1, int(round(0.5 * window_m / max(1e-6, sample_spacing_m))))

        # Circular running maximum: the lap is periodic, so a corner just before
        # the start/finish line must still influence the samples just after it.
        n = kappa.size
        padded = np.concatenate([kappa[-half:], kappa, kappa[:half]])
        windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
        return windows.max(axis=1)[:n]

    def corner_speed_limit(self, curvature: np.ndarray) -> np.ndarray:
        """
        Closed-form steady-state cornering speed for a given curvature.

        Balance lateral demand against the grip the tyre can generate, noting
        that grip itself depends on speed through downforce:

            m * v^2 * kappa = mu_y * (m*g + 0.5*rho*ClA*v^2)

        Solving for v^2:

                        mu_y * m * g
            v^2 = --------------------------------
                   m*kappa - 0.5*rho*ClA*mu_y

        When the denominator is zero or negative the car generates downforce
        faster than the corner demands load: the corner is aerodynamically
        unlimited and the speed ceiling comes from drag or the straight-line
        limit instead. That is exactly the physics of a modern high-downforce
        car through a fast kink, and it falls out of the algebra rather than
        being special-cased.
        """
        kappa = np.abs(np.asarray(curvature, dtype=float))
        m = self.mass_kg
        denominator = m * kappa - 0.5 * self.rho * self.params.downforce_area_m2 * self.mu_lat
        numerator = self.mu_lat * m * GRAVITY

        v_max = self.params.max_speed_ms
        limit = np.full(kappa.shape, v_max, dtype=float)
        valid = denominator > 1e-9
        limit[valid] = np.sqrt(numerator / denominator[valid])
        return np.minimum(limit, v_max)

    # -- longitudinal -------------------------------------------------------

    def tractive_force(
        self, speed: np.ndarray, drs_open: np.ndarray | bool = False
    ) -> np.ndarray:
        """
        Drive force available at the contact patch.

        The lesser of what the power unit can deliver at this speed
        (P/v, with drivetrain losses) and what the rear tyres can transmit
        (mu_x * N). Below roughly 100 km/h the car is traction-limited; above
        it, power-limited.

        DRS reduces downforce and therefore the normal load the driven axle
        can react against, so it is passed through to the grip limit. In
        practice this never binds -- DRS only opens on a straight where the car
        is deep into the power-limited branch -- but omitting it would make the
        traction limit inconsistent with the lateral limit, which uses the
        DRS-adjusted load.
        """
        v = np.maximum(np.asarray(speed, dtype=float), 1.0)
        power = (
            self.params.peak_power_w
            * self.params.drivetrain_efficiency
            * self.params.power_deployment_fraction
        )
        power_limited = power / v
        # Roughly 62% of the normal load sits on the driven axle under power.
        traction_limited = self.mu_long * self.normal_load(v, drs_open) * 0.62
        return np.minimum(power_limited, traction_limited)

    def max_longitudinal_acceleration(
        self, speed: np.ndarray, drs_open: np.ndarray | bool = False
    ) -> np.ndarray:
        """Net forward acceleration at full throttle, after drag."""
        return (
            self.tractive_force(speed, drs_open) - self.drag_force(speed, drs_open)
        ) / self.mass_kg

    def max_braking_deceleration(
        self, speed: np.ndarray, drs_open: np.ndarray | bool = False
    ) -> np.ndarray:
        """
        Braking deceleration, positive-valued.

        Tyre-limited retardation plus the (substantial) aerodynamic drag
        contribution, capped by what the brake system can command.
        """
        tyre = self.mu_long * self.normal_load(speed, drs_open) / self.mass_kg
        aero = self.drag_force(speed, drs_open) / self.mass_kg
        ceiling = self.params.max_brake_deceleration_g * GRAVITY
        return np.minimum(tyre + aero, ceiling)

    # -- combined-slip ------------------------------------------------------

    def available_longitudinal(
        self,
        speed: np.ndarray,
        curvature: np.ndarray,
        *,
        braking: bool,
        drs_open: np.ndarray | bool = False,
    ) -> np.ndarray:
        """
        Longitudinal acceleration still available while cornering.

        The tyre's combined-slip envelope is a superellipse:

            (a_long / a_long_max)^n + (a_lat / a_lat_max)^n = 1

        so the longitudinal capability remaining at a given lateral demand is

            a_long = a_long_max * (1 - (a_lat / a_lat_max)^n)^(1/n)

        n = 2 is the familiar friction circle. Measured tyre data puts the
        exponent nearer 1.6-1.8, which describes an envelope *smaller* than the
        circle: a tyre asked to do two things at once gives up more than the
        circular idealisation suggests. `friction_ellipse_exponent` carries
        that, and it is the main reason this solver does not produce the
        implausibly deep trail-braking a pure friction-circle model does.
        """
        v = np.asarray(speed, dtype=float)
        kappa = np.abs(np.asarray(curvature, dtype=float))

        n = self.params.friction_ellipse_exponent
        a_lat = v**2 * kappa
        a_lat_max = np.maximum(self.max_lateral_acceleration(v, drs_open), 1e-6)
        usage = np.clip(a_lat / a_lat_max, 0.0, 1.0)
        remaining = np.power(np.maximum(0.0, 1.0 - usage**n), 1.0 / n)

        if braking:
            # Drag keeps retarding the car regardless of how much lateral grip
            # the tyre is using, so it sits outside the ellipse scaling.
            tyre = self.mu_long * self.normal_load(v, drs_open) / self.mass_kg
            aero = self.drag_force(v, drs_open) / self.mass_kg
            ceiling = self.params.max_brake_deceleration_g * GRAVITY
            return np.minimum(tyre * remaining + aero, ceiling)

        traction = self.tractive_force(v, drs_open) / self.mass_kg
        drag = self.drag_force(v, drs_open) / self.mass_kg
        return traction * remaining - drag

    # -- convenience --------------------------------------------------------

    def top_speed(self, drs_open: bool = False) -> float:
        """
        Drag-limited top speed: the speed at which tractive force equals drag.

        Solved by bisection because tractive force switches between the
        power-limited and traction-limited branches.
        """
        low, high = 20.0, self.params.max_speed_ms
        for _ in range(60):
            mid = 0.5 * (low + high)
            net = float(
                self.tractive_force(np.array([mid]), drs_open)[0]
                - self.drag_force(np.array([mid]), drs_open)[0]
            )
            if net > 0:
                low = mid
            else:
                high = mid
        return 0.5 * (low + high)
