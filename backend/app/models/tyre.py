"""
Tyre degradation model.

ESTIMATED MODEL. The coefficients in `parameters.py` are hand-chosen, not
fitted to measured tyre data, and this is not a representation of any tyre
manufacturer's product. What it *is* is an explainable, monotonic,
parameterised degradation law whose output feeds the lap-time model through a
derived sensitivity coefficient rather than a magic seconds-per-lap number.

Model
-----
Grip is expressed as a fraction of the compound's peak, and four independent
effects multiply/subtract into it:

  1. WARM-UP        A new tyre is off-peak for the first lap or two.
                    deficit = warmup_deficit * exp(-age / warmup_laps)

  2. LINEAR WEAR    Steady tread loss proportional to age and track severity.
                    loss = wear_rate * severity^p * age

  3. THE CLIFF      A quadratic term that only switches on past a compound-
                    specific age, representing the accelerating loss once the
                    tread is worn through.
                    loss = cliff_rate * max(0, age - cliff_onset)^2

  4. TEMPERATURE    A quadratic penalty for operating away from the compound's
                    optimal track temperature -- in this model symmetric, which
                    is a real simplification: a genuinely overheating tyre
                    degrades far faster than a cold one, it does not merely
                    grip less.

  grip_fraction = 1 - warmup - linear - cliff - temperature   (floored)

Converting grip to lap time
---------------------------
`grip_sensitivity_s_per_grip` in laptime.py answers "how many seconds per lap
does one unit of grip fraction cost on THIS circuit with THIS car?". The tyre
model produces a grip fraction; multiplying gives seconds. That means a
degradation figure quoted in the UI is traceable:

    0.031 grip lost  x  2.05 s per unit grip at Silverstone  =  0.064 s/lap

rather than an invented constant.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .parameters import CompoundParameters, TyreParameters


@dataclass(frozen=True)
class TyreState:
    """A snapshot of one set of tyres, with the model's working shown."""

    compound: str
    age_laps: float
    grip_fraction: float
    warmup_deficit: float
    linear_loss: float
    cliff_loss: float
    temperature_loss: float
    laps_to_cliff: float
    condition: str  # NEW / OPTIMAL / WORKING / DEGRADED / CRITICAL

    @property
    def total_loss(self) -> float:
        return 1.0 - self.grip_fraction


def _condition_label(grip_fraction: float, laps_to_cliff: float) -> str:
    if grip_fraction >= 0.995:
        return "NEW"
    if grip_fraction >= 0.975:
        return "OPTIMAL"
    if laps_to_cliff > 0 and grip_fraction >= 0.945:
        return "WORKING"
    if grip_fraction >= 0.905:
        return "DEGRADED"
    return "CRITICAL"


class TyreModel:
    """
    Degradation model for one compound on one circuit.

    `severity` is the circuit's tyre-energy index (0-1, computed from the
    lap-time solution's lateral-force integral), normalised so that 0.5 is the
    reference severity at which the compound's authored wear rate applies.
    """

    def __init__(
        self,
        compound: CompoundParameters,
        *,
        severity: float = 0.5,
        track_temp_c: float = 38.0,
        params: TyreParameters | None = None,
    ) -> None:
        self.compound = compound
        self.severity = float(np.clip(severity, 0.05, 1.0))
        self.track_temp_c = track_temp_c
        self.params = params or TyreParameters()

    # -- individual effects -------------------------------------------------

    @property
    def severity_multiplier(self) -> float:
        """Wear scales super-linearly with the energy put through the tyre."""
        return float((self.severity / 0.5) ** self.params.severity_exponent)

    def effective_wear_rate(self, fuel_mass_kg: float = 0.0) -> float:
        """
        Linear grip loss per lap, after circuit severity and fuel load.

        A heavier car puts more energy through the tyre, so the wear rate is
        raised by `fuel_wear_coupling` per kilogram carried.
        """
        base = self.compound.wear_rate_per_lap * self.severity_multiplier
        return base + self.params.fuel_wear_coupling * fuel_mass_kg * self.severity_multiplier

    def temperature_loss(self) -> float:
        """
        Grip lost to running away from the compound's optimal window.

        Quadratic and symmetric. Real tyres are strongly asymmetric here --
        overheating is much more damaging than being cold -- so this term is
        the model's weakest simplification and is flagged as such in the docs.
        """
        delta = abs(self.track_temp_c - self.compound.optimal_track_temp_c)
        return self.compound.temp_sensitivity_per_c * delta * (1.0 + delta / 45.0)

    # -- state --------------------------------------------------------------

    def grip_fraction(
        self, age_laps: float | np.ndarray, fuel_mass_kg: float = 0.0
    ) -> np.ndarray:
        """Vectorised grip fraction as a function of tyre age in laps."""
        age = np.asarray(age_laps, dtype=float)

        warmup = self.compound.warmup_grip_deficit * np.exp(
            -age / max(0.2, self.compound.warmup_laps)
        )
        linear = self.effective_wear_rate(fuel_mass_kg) * age
        past_cliff = np.maximum(0.0, age - self.compound.cliff_onset_laps)
        cliff = self.compound.cliff_rate_per_lap2 * past_cliff**2
        temperature = self.temperature_loss()

        grip = 1.0 - warmup - linear - cliff - temperature
        return np.maximum(grip, self.params.minimum_grip_fraction)

    def state(self, age_laps: float, fuel_mass_kg: float = 0.0) -> TyreState:
        """Full explainable state at a given age -- every term broken out."""
        age = float(age_laps)
        warmup = float(
            self.compound.warmup_grip_deficit
            * np.exp(-age / max(0.2, self.compound.warmup_laps))
        )
        linear = self.effective_wear_rate(fuel_mass_kg) * age
        past_cliff = max(0.0, age - self.compound.cliff_onset_laps)
        cliff = self.compound.cliff_rate_per_lap2 * past_cliff**2
        temperature = self.temperature_loss()
        grip = max(
            self.params.minimum_grip_fraction,
            1.0 - warmup - linear - cliff - temperature,
        )
        laps_to_cliff = self.compound.cliff_onset_laps - age

        return TyreState(
            compound=self.compound.compound,
            age_laps=age,
            grip_fraction=grip,
            warmup_deficit=warmup,
            linear_loss=linear,
            cliff_loss=cliff,
            temperature_loss=temperature,
            laps_to_cliff=laps_to_cliff,
            condition=_condition_label(grip, laps_to_cliff),
        )

    # -- lap-time coupling --------------------------------------------------

    def lap_time_delta_s(
        self,
        age_laps: float | np.ndarray,
        grip_sensitivity_s: float,
        fuel_mass_kg: float = 0.0,
    ) -> np.ndarray:
        """
        Lap time lost to tyre condition, in seconds, relative to a fresh tyre
        of the *fastest* compound.

        Two components:
          - the compound's intrinsic peak-grip offset (a Hard is slower than a
            Soft even when both are new)
          - the degradation accumulated at this age

        Both are converted through the circuit's grip sensitivity, so the
        result is in seconds on this specific track with this specific car.
        """
        compound_offset = 1.0 - self.compound.peak_grip_scale
        degradation = 1.0 - self.grip_fraction(age_laps, fuel_mass_kg)
        return (compound_offset + degradation) * grip_sensitivity_s

    def degradation_rate_s_per_lap(
        self,
        age_laps: float,
        grip_sensitivity_s: float,
        fuel_mass_kg: float = 0.0,
    ) -> float:
        """
        Instantaneous degradation rate at a given age, in seconds per lap.

        The analytic derivative of the grip law:

            d(grip_loss)/d(age) = wear_rate
                                + 2 * cliff_rate * max(0, age - onset)
                                - (warmup_deficit / warmup_laps) * exp(-age/warmup_laps)

        The warm-up term is negative early in a stint, which is why a fresh
        tyre can genuinely get *faster* for the first lap or two before wear
        takes over -- a real effect the model reproduces rather than smooths
        away.
        """
        wear = self.effective_wear_rate(fuel_mass_kg)
        past_cliff = max(0.0, age_laps - self.compound.cliff_onset_laps)
        cliff = 2.0 * self.compound.cliff_rate_per_lap2 * past_cliff
        warmup_recovery = (
            self.compound.warmup_grip_deficit / max(0.2, self.compound.warmup_laps)
        ) * float(np.exp(-age_laps / max(0.2, self.compound.warmup_laps)))
        return (wear + cliff - warmup_recovery) * grip_sensitivity_s

    def usable_life_laps(self, fuel_mass_kg: float = 0.0) -> float:
        """
        Age at which grip falls below the model's usable floor.

        Solved by bisection on the (monotonic past warm-up) grip curve rather
        than read from a table, so it responds to severity, temperature and
        fuel load.
        """
        low, high = 0.0, 120.0
        floor = self.params.minimum_grip_fraction + 0.005
        if float(self.grip_fraction(high, fuel_mass_kg)) > floor:
            return high
        for _ in range(50):
            mid = 0.5 * (low + high)
            if float(self.grip_fraction(mid, fuel_mass_kg)) > floor:
                low = mid
            else:
                high = mid
        return 0.5 * (low + high)

    def projected_state(
        self,
        current_age: float,
        laps_ahead: int,
        grip_sensitivity_s: float,
        fuel_mass_kg: float = 0.0,
    ) -> dict:
        """
        Forward projection used by the AI Race Engineer and the strategy view.

        Returns the model's own working so the answer can be audited.
        """
        future_age = current_age + laps_ahead
        now = self.state(current_age, fuel_mass_kg)
        later = self.state(future_age, fuel_mass_kg)
        delta_now = float(
            self.lap_time_delta_s(current_age, grip_sensitivity_s, fuel_mass_kg)
        )
        delta_later = float(
            self.lap_time_delta_s(future_age, grip_sensitivity_s, fuel_mass_kg)
        )
        return {
            "compound": self.compound.compound,
            "current_age_laps": current_age,
            "projected_age_laps": future_age,
            "current_grip_fraction": now.grip_fraction,
            "projected_grip_fraction": later.grip_fraction,
            "current_deficit_s": delta_now,
            "projected_deficit_s": delta_later,
            "additional_loss_s": delta_later - delta_now,
            "degradation_rate_s_per_lap": self.degradation_rate_s_per_lap(
                current_age, grip_sensitivity_s, fuel_mass_kg
            ),
            "usable_life_laps": self.usable_life_laps(fuel_mass_kg),
            "condition": later.condition,
        }


def confidence_from_extrapolation(age_laps: float, nominal_life: float) -> float:
    """
    A stated confidence for a degradation projection.

    Confidence is high while the tyre is inside the age range the model is
    parameterised for, and decays once the projection is extrapolating past
    the compound's nominal life -- where the quadratic cliff term dominates and
    is least trustworthy. Reported so the UI never presents an extrapolation
    with the same authority as an interpolation.
    """
    if nominal_life <= 0:
        return 0.5
    ratio = age_laps / nominal_life
    if ratio <= 0.75:
        return 0.92
    if ratio <= 1.0:
        return 0.92 - 0.35 * (ratio - 0.75) / 0.25
    return max(0.28, 0.57 - 0.45 * (ratio - 1.0))
