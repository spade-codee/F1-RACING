"""
Driver, team and car entry list.

SYNTHETIC DATA. These are fictional drivers and constructors, not real people
or real teams. They exist so the platform has a plausible, internally
consistent grid to simulate against out of the box.

Every driver is described by a small set of *performance coefficients* rather
than a rating out of 100. Each coefficient has a defined physical meaning and
enters the models at a specific point:

    pace_scale          multiplies the grip the lap-time solver is given, so a
                        slower driver is slower in the physically coherent way
                        (lower corner speeds, later on the throttle) rather
                        than by a flat time penalty
    consistency_sigma_s standard deviation of lap-to-lap noise, seconds
    tyre_management     multiplies the tyre model's wear rate (below 1.0 = the
                        driver preserves the tyre)
    qualifying_delta_s  one-lap pace offset relative to the driver's race pace,
                        capturing drivers who over- or under-perform on a
                        single lap
    wet_skill           grip multiplier applied only in wet conditions
    racecraft           logistic-slope multiplier in the overtaking model
    start_delta_s       mean time gained/lost on lap 1 versus grid position

There is deliberately no composite "driver rating". Any such number would be a
weighted sum whose weights are arbitrary; the coefficients above are each
individually meaningful and are what the simulation actually consumes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Team:
    """A constructor. `car_performance` scales the car's power and downforce."""

    id: str
    name: str
    short_name: str
    colour: str  # hex, used as the identity colour throughout the UI
    accent: str
    power_scale: float  # multiplies peak_power_w
    downforce_scale: float  # multiplies downforce_area_m2
    drag_scale: float  # multiplies drag_area_m2
    pit_crew_mean_s: float  # mean stationary time
    pit_crew_sigma_s: float
    reliability: float  # 1.0 = never fails; scales the DNF hazard
    base_colour_dark: str


@dataclass(frozen=True)
class Driver:
    """A competitor with the coefficients the simulation consumes."""

    id: str
    code: str  # three-letter code
    number: int
    first_name: str
    last_name: str
    nationality: str
    country_code: str
    team_id: str
    pace_scale: float
    consistency_sigma_s: float
    tyre_management: float
    qualifying_delta_s: float
    wet_skill: float
    racecraft: float
    start_delta_s: float
    experience_races: int

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def short_name(self) -> str:
        return f"{self.first_name[0]}. {self.last_name}"


# --------------------------------------------------------------------------
# Teams -- five fictional constructors spanning a realistic performance spread
# --------------------------------------------------------------------------

TEAMS: tuple[Team, ...] = (
    Team(
        id="apex",
        name="Apex Dynamics",
        short_name="Apex",
        colour="#22D3EE",
        accent="#0891B2",
        base_colour_dark="#083344",
        power_scale=1.000,
        downforce_scale=1.000,
        drag_scale=1.000,
        pit_crew_mean_s=2.42,
        pit_crew_sigma_s=0.31,
        reliability=0.97,
    ),
    Team(
        id="meridian",
        name="Meridian Racing",
        short_name="Meridian",
        colour="#F97316",
        accent="#C2410C",
        base_colour_dark="#431407",
        power_scale=0.994,
        downforce_scale=0.992,
        drag_scale=1.004,
        pit_crew_mean_s=2.51,
        pit_crew_sigma_s=0.36,
        reliability=0.955,
    ),
    Team(
        id="valkyr",
        name="Valkyr Motorsport",
        short_name="Valkyr",
        colour="#A78BFA",
        accent="#7C3AED",
        base_colour_dark="#2E1065",
        power_scale=0.988,
        downforce_scale=0.983,
        drag_scale=0.996,
        pit_crew_mean_s=2.58,
        pit_crew_sigma_s=0.42,
        reliability=0.942,
    ),
    Team(
        id="northstar",
        name="Northstar GP",
        short_name="Northstar",
        colour="#34D399",
        accent="#059669",
        base_colour_dark="#022C22",
        power_scale=0.979,
        downforce_scale=0.974,
        drag_scale=1.010,
        pit_crew_mean_s=2.71,
        pit_crew_sigma_s=0.48,
        reliability=0.930,
    ),
    Team(
        id="cinder",
        name="Cinder Works",
        short_name="Cinder",
        colour="#F43F5E",
        accent="#BE123C",
        base_colour_dark="#4C0519",
        power_scale=0.968,
        downforce_scale=0.962,
        drag_scale=1.018,
        pit_crew_mean_s=2.84,
        pit_crew_sigma_s=0.55,
        reliability=0.912,
    ),
)

TEAMS_BY_ID: dict[str, Team] = {t.id: t for t in TEAMS}


# --------------------------------------------------------------------------
# Drivers -- two per team
# --------------------------------------------------------------------------

DRIVERS: tuple[Driver, ...] = (
    Driver(
        id="l-vance",
        code="VAN",
        number=1,
        first_name="Luca",
        last_name="Vance",
        nationality="Italian",
        country_code="IT",
        team_id="apex",
        pace_scale=1.0000,
        consistency_sigma_s=0.098,
        tyre_management=0.93,
        qualifying_delta_s=-0.14,
        wet_skill=1.030,
        racecraft=1.18,
        start_delta_s=-0.18,
        experience_races=142,
    ),
    Driver(
        id="k-nordvik",
        code="NOR",
        number=14,
        first_name="Kaspar",
        last_name="Nordvik",
        nationality="Norwegian",
        country_code="NO",
        team_id="apex",
        pace_scale=0.9988,
        consistency_sigma_s=0.121,
        tyre_management=0.99,
        qualifying_delta_s=-0.05,
        wet_skill=0.995,
        racecraft=1.04,
        start_delta_s=0.05,
        experience_races=63,
    ),
    Driver(
        id="r-santos",
        code="SAN",
        number=7,
        first_name="Rafael",
        last_name="Santos",
        nationality="Brazilian",
        country_code="BR",
        team_id="meridian",
        pace_scale=0.9992,
        consistency_sigma_s=0.109,
        tyre_management=0.96,
        qualifying_delta_s=-0.09,
        wet_skill=1.045,
        racecraft=1.15,
        start_delta_s=-0.22,
        experience_races=118,
    ),
    Driver(
        id="e-fournier",
        code="FOU",
        number=23,
        first_name="Élodie",
        last_name="Fournier",
        nationality="French",
        country_code="FR",
        team_id="meridian",
        pace_scale=0.9979,
        consistency_sigma_s=0.132,
        tyre_management=0.91,
        qualifying_delta_s=0.08,
        wet_skill=1.020,
        racecraft=1.09,
        start_delta_s=-0.06,
        experience_races=47,
    ),
    Driver(
        id="d-okafor",
        code="OKA",
        number=11,
        first_name="Daniel",
        last_name="Okafor",
        nationality="British",
        country_code="GB",
        team_id="valkyr",
        pace_scale=0.9983,
        consistency_sigma_s=0.115,
        tyre_management=0.95,
        qualifying_delta_s=-0.11,
        wet_skill=1.010,
        racecraft=1.12,
        start_delta_s=-0.11,
        experience_races=96,
    ),
    Driver(
        id="s-yamada",
        code="YAM",
        number=31,
        first_name="Sora",
        last_name="Yamada",
        nationality="Japanese",
        country_code="JP",
        team_id="valkyr",
        pace_scale=0.9971,
        consistency_sigma_s=0.144,
        tyre_management=1.02,
        qualifying_delta_s=0.13,
        wet_skill=0.985,
        racecraft=0.97,
        start_delta_s=0.09,
        experience_races=28,
    ),
    Driver(
        id="m-keller",
        code="KEL",
        number=44,
        first_name="Marta",
        last_name="Keller",
        nationality="German",
        country_code="DE",
        team_id="northstar",
        pace_scale=0.9976,
        consistency_sigma_s=0.118,
        tyre_management=0.94,
        qualifying_delta_s=-0.06,
        wet_skill=1.055,
        racecraft=1.11,
        start_delta_s=-0.14,
        experience_races=134,
    ),
    Driver(
        id="a-delacroix",
        code="DEL",
        number=18,
        first_name="Antoine",
        last_name="Delacroix",
        nationality="Belgian",
        country_code="BE",
        team_id="northstar",
        pace_scale=0.9963,
        consistency_sigma_s=0.151,
        tyre_management=1.05,
        qualifying_delta_s=0.18,
        wet_skill=0.972,
        racecraft=0.94,
        start_delta_s=0.14,
        experience_races=19,
    ),
    Driver(
        id="c-mbeki",
        code="MBE",
        number=27,
        first_name="Chidi",
        last_name="Mbeki",
        nationality="South African",
        country_code="ZA",
        team_id="cinder",
        pace_scale=0.9969,
        consistency_sigma_s=0.127,
        tyre_management=0.97,
        qualifying_delta_s=-0.03,
        wet_skill=1.015,
        racecraft=1.06,
        start_delta_s=-0.08,
        experience_races=71,
    ),
    Driver(
        id="j-halvorsen",
        code="HAL",
        number=55,
        first_name="Jonas",
        last_name="Halvorsen",
        nationality="Danish",
        country_code="DK",
        team_id="cinder",
        pace_scale=0.9955,
        consistency_sigma_s=0.163,
        tyre_management=1.08,
        qualifying_delta_s=0.22,
        wet_skill=0.960,
        racecraft=0.91,
        start_delta_s=0.17,
        experience_races=12,
    ),
)

DRIVERS_BY_ID: dict[str, Driver] = {d.id: d for d in DRIVERS}


def team_for(driver: Driver) -> Team:
    return TEAMS_BY_ID[driver.team_id]


def driver_colour(driver: Driver) -> str:
    """
    Identity colour for a driver.

    Both cars in a team share the constructor colour; the second driver is
    distinguished by a dashed stroke and a lighter marker in the UI rather
    than by a different hue, which is how timing graphics actually do it.
    """
    return TEAMS_BY_ID[driver.team_id].colour


def teammate_of(driver_id: str) -> Driver | None:
    driver = DRIVERS_BY_ID.get(driver_id)
    if driver is None:
        return None
    for other in DRIVERS:
        if other.team_id == driver.team_id and other.id != driver.id:
            return other
    return None


def default_grid() -> list[str]:
    """
    Default starting order, fastest car first, alternating teams.

    Used when the caller does not supply a grid: it is a plausible qualifying
    result rather than a random shuffle, so the out-of-the-box race looks
    sensible.
    """
    return [d.id for d in sorted(DRIVERS, key=lambda d: -(d.pace_scale + 0.0004 * (0 if d.qualifying_delta_s > 0 else 1)))]
