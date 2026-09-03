"""
Physical and modelling parameters for the Race Intelligence simulation stack.

EVERY number in this module is an *estimate*. None of it is derived from a
Formula 1 team's internal data. Values are chosen so the resulting lap times,
corner speeds and degradation rates land in a plausible order-of-magnitude
range for a modern high-downforce open-wheel car, and so that the *relative*
behaviour of the models (compound A vs compound B, low-downforce circuit vs
high-downforce circuit) is directionally correct.

This module is deliberately the single place where such constants live.
See docs/simulation-model.md for the derivations and docs/data-sources.md for
provenance. It is also the natural hand-off point for a MATLAB/Simulink
workflow: an offline model can be identified there and its fitted parameters
exported straight into VehicleParameters / TyreParameters without touching the
simulation code.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal

# --------------------------------------------------------------------------
# Environment
# --------------------------------------------------------------------------

GRAVITY = 9.80665  # m/s^2
SEA_LEVEL_AIR_DENSITY = 1.225  # kg/m^3 at 15 degC, 101.325 kPa

TyreCompound = Literal["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"]

COMPOUND_ORDER: tuple[TyreCompound, ...] = (
    "SOFT",
    "MEDIUM",
    "HARD",
    "INTERMEDIATE",
    "WET",
)

DRY_COMPOUNDS: tuple[TyreCompound, ...] = ("SOFT", "MEDIUM", "HARD")


def air_density(altitude_m: float = 0.0, air_temp_c: float = 25.0) -> float:
    """
    Air density from the barometric formula plus an ideal-gas temperature
    correction. Matters because every aerodynamic force in the vehicle model
    scales linearly with rho -- Mexico City (2200 m) is a genuinely different
    aerodynamic problem to Monza (160 m).

        rho = rho_0 * (1 - 2.25577e-5 * h)^4.25588 * (288.15 / T)
    """
    pressure_ratio = max(0.0, 1.0 - 2.25577e-5 * altitude_m) ** 4.25588
    temperature_ratio = 288.15 / (air_temp_c + 273.15)
    return SEA_LEVEL_AIR_DENSITY * pressure_ratio * temperature_ratio


# --------------------------------------------------------------------------
# Vehicle
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class VehicleParameters:
    """
    Point-mass vehicle description used by the quasi-steady-state lap-time
    solver. This is an intentionally simplified model: no suspension, no
    weight transfer, no yaw dynamics, no transient aero. It captures the four
    effects that dominate lap time -- power, drag, downforce and tyre grip --
    and nothing else.

    drag_area is C_d * A and downforce_area is C_l * A, so that

        F_drag  = 0.5 * rho * drag_area      * v^2
        F_down  = 0.5 * rho * downforce_area * v^2

    Aero balance is expressed as a single pair of areas rather than a full
    aero map; a downforce "level" (see at_downforce_level) trades the two off
    against each other along a realistic drag-vs-downforce polar.
    """

    name: str = "Reference high-downforce open-wheel car"

    # Mass
    chassis_mass_kg: float = 798.0  # car + driver, no fuel
    fuel_capacity_kg: float = 110.0

    # Power unit
    peak_power_w: float = 760_000.0  # ~1020 hp combined ICE + ERS
    drivetrain_efficiency: float = 0.94
    power_deployment_fraction: float = 1.0  # 1.0 = full deployment available

    # Aerodynamics (reference / medium downforce trim)
    drag_area_m2: float = 1.32  # C_d * A
    downforce_area_m2: float = 5.10  # C_l * A
    drs_drag_reduction: float = 0.185  # fraction of drag_area removed, DRS open
    drs_downforce_loss: float = 0.140  # fraction of downforce_area lost, DRS open

    # Tyre / chassis grip (dry, fresh reference compound, nominal temperature)
    friction_lateral: float = 1.78
    friction_longitudinal: float = 1.72

    # Combined-slip envelope exponent. 2.0 is the textbook friction circle;
    # measured tyre data sits nearer 1.6-1.8, describing a smaller envelope.
    friction_ellipse_exponent: float = 1.70

    # Transient load-build allowance. A steady-state solver would let the car
    # snap between lateral limits instantaneously; these two constants define
    # the distance window over which it is instead held to the tightest nearby
    # curvature. See VehicleModel.effective_curvature.
    transient_time_constant_s: float = 0.34
    transient_reference_speed_ms: float = 62.0

    # Global grip calibration, fitted against published lap records across the
    # circuit library (see scripts/calibrate.py). A QSS solver on approximate
    # geometry with a perfect driver is systematically optimistic; this single
    # scalar absorbs that bias without distorting the relative behaviour of the
    # model. It is ONE number for the whole library, not a per-circuit fudge --
    # the per-circuit residuals that remain are reported honestly by the API.
    grip_calibration: float = 1.000

    # Braking: the deceleration ceiling the brake system itself can command,
    # before the tyre/aero limit is applied. Modern cars are tyre-limited
    # almost everywhere, so this rarely binds except at very low speed.
    max_brake_deceleration_g: float = 6.0

    # Speed ceiling used to bound the solver (drag-limited top speed usually
    # binds first; this is a numerical guard, not a physical claim).
    max_speed_ms: float = 105.0

    # Gearbox -- used to synthesise gear and RPM channels from the speed trace.
    # Expressed as engine revolutions per wheel revolution, so
    #     rpm = (v / (2*pi*r_wheel)) * ratio * 60
    # The set is sized so eighth gear reaches the limiter at about 357 km/h and
    # first tops out near 112 km/h, giving the ~3.2:1 overall spread this class
    # of car runs. Getting the top ratio right matters: too short and the model
    # would never select the upper gears at all.
    gear_ratios: tuple[float, ...] = (
        18.20,
        15.40,
        13.10,
        11.20,
        9.60,
        8.20,
        6.80,
        5.70,
    )
    engine_rpm_limit: float = 15_000.0
    engine_rpm_idle: float = 4_500.0

    def at_downforce_level(self, level: float) -> "VehicleParameters":
        """
        Return a copy of the car in a different aerodynamic trim.

        level runs 0.0 (minimum-drag, Monza-style rear wing) to 1.0
        (maximum-downforce, Monaco-style). The trade is modelled along a
        simple drag polar: induced drag grows faster than linearly with
        downforce, so buying the last 20% of downforce costs disproportionately
        more drag than the first 20%.

            downforce_area = df_min + (df_max - df_min) * level
            drag_area      = drag_min + drag_span * level^1.55

        The coefficients are fitted so that level 0 gives roughly 355 km/h
        drag-limited top speed and level 1 roughly 290 km/h, which brackets the
        realistic range for this class of car.
        """
        level = min(1.0, max(0.0, level))
        df_min, df_max = 3.95, 6.35
        drag_min, drag_span = 1.08, 0.62
        downforce = df_min + (df_max - df_min) * level
        drag = drag_min + drag_span * level**1.55
        return replace(self, drag_area_m2=drag, downforce_area_m2=downforce)

    def with_grip_scale(self, scale: float) -> "VehicleParameters":
        """Scale both friction coefficients -- the hook the tyre model uses."""
        return replace(
            self,
            friction_lateral=self.friction_lateral * scale,
            friction_longitudinal=self.friction_longitudinal * scale,
        )

    def with_power_scale(self, scale: float) -> "VehicleParameters":
        return replace(self, peak_power_w=self.peak_power_w * scale)


REFERENCE_CAR = VehicleParameters()


# --------------------------------------------------------------------------
# Tyres
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class CompoundParameters:
    """
    Per-compound tyre description.

    peak_grip_scale multiplies the vehicle's reference friction coefficients.
    wear_rate_per_lap is the *linear* grip loss per lap at the reference track
    severity and reference temperature. cliff_onset_laps is where the quadratic
    term switches on -- the model's representation of the non-linear
    performance drop as the tread runs out.
    """

    compound: TyreCompound
    label: str
    peak_grip_scale: float
    wear_rate_per_lap: float  # fractional grip loss per lap (linear term)
    cliff_onset_laps: float
    cliff_rate_per_lap2: float  # quadratic grip loss beyond the cliff onset
    warmup_laps: float  # laps to reach peak grip from new
    warmup_grip_deficit: float  # grip deficit on lap 1 of a stint
    optimal_track_temp_c: float
    temp_sensitivity_per_c: float  # grip loss per degC away from optimum
    nominal_life_laps: float  # indicative stint length at reference severity
    wet_capability: float  # 0 = slick, 1 = full wet


TYRE_COMPOUNDS: dict[str, CompoundParameters] = {
    "SOFT": CompoundParameters(
        compound="SOFT",
        label="Soft",
        peak_grip_scale=1.000,
        wear_rate_per_lap=0.00190,
        cliff_onset_laps=16.0,
        cliff_rate_per_lap2=0.00034,
        warmup_laps=1.2,
        warmup_grip_deficit=0.010,
        optimal_track_temp_c=36.0,
        temp_sensitivity_per_c=0.00105,
        nominal_life_laps=22.0,
        wet_capability=0.0,
    ),
    "MEDIUM": CompoundParameters(
        compound="MEDIUM",
        label="Medium",
        peak_grip_scale=0.9865,
        wear_rate_per_lap=0.00125,
        cliff_onset_laps=25.0,
        cliff_rate_per_lap2=0.00024,
        warmup_laps=1.9,
        warmup_grip_deficit=0.016,
        optimal_track_temp_c=39.0,
        temp_sensitivity_per_c=0.00088,
        nominal_life_laps=33.0,
        wet_capability=0.0,
    ),
    "HARD": CompoundParameters(
        compound="HARD",
        label="Hard",
        peak_grip_scale=0.9720,
        wear_rate_per_lap=0.00085,
        cliff_onset_laps=36.0,
        cliff_rate_per_lap2=0.00017,
        warmup_laps=2.8,
        warmup_grip_deficit=0.023,
        optimal_track_temp_c=43.0,
        temp_sensitivity_per_c=0.00072,
        nominal_life_laps=46.0,
        wet_capability=0.0,
    ),
    "INTERMEDIATE": CompoundParameters(
        compound="INTERMEDIATE",
        label="Intermediate",
        peak_grip_scale=0.8600,
        wear_rate_per_lap=0.00170,
        cliff_onset_laps=22.0,
        cliff_rate_per_lap2=0.00028,
        warmup_laps=1.0,
        warmup_grip_deficit=0.008,
        optimal_track_temp_c=22.0,
        temp_sensitivity_per_c=0.00120,
        nominal_life_laps=28.0,
        wet_capability=0.6,
    ),
    "WET": CompoundParameters(
        compound="WET",
        label="Full Wet",
        peak_grip_scale=0.7800,
        wear_rate_per_lap=0.00135,
        cliff_onset_laps=28.0,
        cliff_rate_per_lap2=0.00022,
        warmup_laps=0.8,
        warmup_grip_deficit=0.006,
        optimal_track_temp_c=16.0,
        temp_sensitivity_per_c=0.00130,
        nominal_life_laps=34.0,
        wet_capability=1.0,
    ),
}


@dataclass(frozen=True)
class TyreParameters:
    """Global tyre-model settings shared across compounds."""

    compounds: dict[str, CompoundParameters] = field(
        default_factory=lambda: dict(TYRE_COMPOUNDS)
    )
    # Grip floor: below this fraction of peak the model stops extrapolating,
    # because a real tyre in that state is a retirement, not a lap time.
    minimum_grip_fraction: float = 0.72
    # How strongly circuit tyre-energy severity scales the linear wear term.
    severity_exponent: float = 1.35
    # Fuel load raises tyre energy; a heavier car wears the tyre faster.
    # Sized so a full tank (~110 kg) raises the wear rate by roughly 60% over
    # an empty one, which is the right order for the energy difference and
    # keeps the term secondary to the compound's own wear rate.
    fuel_wear_coupling: float = 0.000008  # extra fractional wear/lap per kg


REFERENCE_TYRES = TyreParameters()


# --------------------------------------------------------------------------
# Race / operational parameters
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RaceParameters:
    """
    Operational constants for the race simulation. Distinct from the physics:
    these describe the *sport*, not the car.
    """

    # Fuel
    fuel_burn_kg_per_lap_reference: float = 1.82  # per 5.5 km of racing
    starting_fuel_margin_kg: float = 1.5  # reserve carried to the flag

    # Pit stops
    stationary_time_mean_s: float = 2.55
    stationary_time_sigma_s: float = 0.42
    stationary_time_floor_s: float = 1.90
    botched_stop_probability: float = 0.020
    botched_stop_extra_s: float = 6.5

    # Race start
    grid_position_time_penalty_s: float = 0.28  # per grid slot on lap 1
    start_performance_sigma_s: float = 0.55

    # Traffic / dirty air
    dirty_air_threshold_s: float = 1.6  # gap under which the follower loses time
    dirty_air_max_loss_s: float = 0.42  # loss at zero gap
    drs_gap_threshold_s: float = 1.0
    drs_benefit_s: float = 0.32  # lap-time benefit when DRS is available

    # Overtaking
    base_overtake_sensitivity: float = 1.35  # logistic slope on pace delta
    overtake_pace_threshold_s: float = 0.35  # delta for ~50% pass on an easy track

    # Safety car
    safety_car_lap_time_multiplier: float = 1.42
    safety_car_min_laps: int = 3
    safety_car_max_laps: int = 6
    virtual_safety_car_multiplier: float = 1.28
    safety_car_pit_loss_fraction: float = 0.52  # pit loss is cheaper behind the SC

    # Reliability
    base_dnf_probability_per_race: float = 0.055

    # Lap-time noise
    driver_lap_noise_sigma_s: float = 0.135
    track_evolution_total_s: float = 0.85  # grip gain from lap 1 to the flag


REFERENCE_RACE = RaceParameters()


# --------------------------------------------------------------------------
# Provenance labelling -- used by the API and surfaced in the UI
# --------------------------------------------------------------------------

Provenance = Literal["PUBLIC", "SIMULATED", "ESTIMATED", "MODEL_OUTPUT"]

PROVENANCE_NOTES: dict[str, str] = {
    "PUBLIC": "Sourced from publicly published reference material.",
    "SIMULATED": "Produced by this platform's stochastic race simulation.",
    "ESTIMATED": "Hand-estimated parameter; not a measured value.",
    "MODEL_OUTPUT": "Computed by this platform's deterministic physical models.",
}
