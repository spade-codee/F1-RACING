"""Driver and team schemas."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field

from .common import ModelAssumptions, Schema

if TYPE_CHECKING:  # pragma: no cover
    from ..data.entrants import Driver, Team


class TeamSchema(Schema):
    id: str
    name: str
    short_name: str
    colour: str
    accent: str
    base_colour_dark: str
    power_scale: float
    downforce_scale: float
    drag_scale: float
    pit_crew_mean_s: float
    pit_crew_sigma_s: float
    reliability: float


class DriverCoefficients(Schema):
    """
    The coefficients the simulation actually consumes.

    Exposed rather than hidden behind a composite rating, because a composite
    would be an arbitrary weighted sum while each of these has a defined entry
    point in the models.
    """

    pace_scale: float = Field(description="Multiplies grip in the lap-time solver")
    consistency_sigma_s: float = Field(description="Lap-to-lap noise, seconds")
    tyre_management: float = Field(description="Multiplies the tyre wear rate")
    qualifying_delta_s: float = Field(description="One-lap offset vs race pace")
    wet_skill: float = Field(description="Grip multiplier applied in the wet only")
    racecraft: float = Field(description="Logistic slope in the overtaking model")
    start_delta_s: float = Field(description="Mean time gained on lap 1")


class DriverSummarySchema(Schema):
    id: str
    code: str
    number: int
    first_name: str
    last_name: str
    name: str
    nationality: str
    country_code: str
    team_id: str
    team_name: str
    colour: str
    experience_races: int
    coefficients: DriverCoefficients


class CircuitPaceSchema(Schema):
    circuit_id: str
    circuit_name: str
    modelled_lap_time_s: float
    delta_to_fastest_s: float
    rank: int


class DriverDetailSchema(DriverSummarySchema):
    teammate_id: str | None
    teammate_name: str | None
    team: TeamSchema
    assumptions: ModelAssumptions


# --------------------------------------------------------------------------


def team_schema(team: "Team") -> TeamSchema:
    return TeamSchema(
        id=team.id,
        name=team.name,
        short_name=team.short_name,
        colour=team.colour,
        accent=team.accent,
        base_colour_dark=team.base_colour_dark,
        power_scale=team.power_scale,
        downforce_scale=team.downforce_scale,
        drag_scale=team.drag_scale,
        pit_crew_mean_s=team.pit_crew_mean_s,
        pit_crew_sigma_s=team.pit_crew_sigma_s,
        reliability=team.reliability,
    )


def driver_summary(driver: "Driver") -> DriverSummarySchema:
    from ..data.entrants import TEAMS_BY_ID

    team = TEAMS_BY_ID[driver.team_id]
    return DriverSummarySchema(
        id=driver.id,
        code=driver.code,
        number=driver.number,
        first_name=driver.first_name,
        last_name=driver.last_name,
        name=driver.name,
        nationality=driver.nationality,
        country_code=driver.country_code,
        team_id=driver.team_id,
        team_name=team.name,
        colour=team.colour,
        experience_races=driver.experience_races,
        coefficients=DriverCoefficients(
            pace_scale=driver.pace_scale,
            consistency_sigma_s=driver.consistency_sigma_s,
            tyre_management=driver.tyre_management,
            qualifying_delta_s=driver.qualifying_delta_s,
            wet_skill=driver.wet_skill,
            racecraft=driver.racecraft,
            start_delta_s=driver.start_delta_s,
        ),
    )


def driver_detail(driver: "Driver") -> DriverDetailSchema:
    from ..data.entrants import TEAMS_BY_ID, teammate_of

    team = TEAMS_BY_ID[driver.team_id]
    mate = teammate_of(driver.id)
    summary = driver_summary(driver)

    return DriverDetailSchema(
        **summary.model_dump(),
        teammate_id=mate.id if mate else None,
        teammate_name=mate.name if mate else None,
        team=team_schema(team),
        assumptions=ModelAssumptions(
            model_name="Synthetic driver performance coefficients",
            provenance="SIMULATED",
            assumptions=[
                "Drivers and constructors in this platform are fictional. They do "
                "not represent real competitors.",
                "Driver pace enters the lap-time model as a grip scale, so the "
                "penalty is larger at corner-dominated circuits than at "
                "power-dominated ones.",
                "There is deliberately no composite driver rating: every "
                "coefficient has a specific entry point in the models.",
            ],
            limitations=[
                "Coefficients are hand-authored to span a plausible spread, not "
                "fitted to any observed performance.",
                "Driver form, development over a season and track-specific "
                "affinity are not modelled.",
            ],
        ),
    )
