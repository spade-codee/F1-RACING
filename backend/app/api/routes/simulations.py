"""Race simulation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ...data.circuits.definitions import ALL_CIRCUITS
from ...data.entrants import DRIVERS, DRIVERS_BY_ID
from ...schemas.common import JobProgress
from ...schemas.simulation import (
    ConditionsSchema,
    EntrySchema,
    MonteCarloRequest,
    PitWallDebriefSchema,
    PitWallRequest,
    RaceSimulationRequest,
    SeasonRequest,
)
from ...simulation.jobs import Job, registry, report_progress
from ...simulation.monte_carlo import MonteCarloEngine, StrategyPlan
from ...simulation.pit_wall import PitWall
from ...simulation.race_engine import (
    RaceEntry,
    RaceSimulator,
    default_entries,
    default_stop_lap,
)
from ...simulation.race_model import Conditions, RaceModel
from ...simulation.season import simulate_season

router = APIRouter(prefix="/simulations", tags=["simulations"])


def _conditions(schema: ConditionsSchema) -> Conditions:
    return Conditions(
        track_temp_c=schema.track_temp_c,
        air_temp_c=schema.air_temp_c,
        rain_probability=schema.rain_probability,
        humidity_pct=schema.humidity_pct,
        wind_kph=schema.wind_kph,
        is_wet=schema.is_wet,
    )


def _validate_drivers(entries: list[EntrySchema]) -> None:
    unknown = [e.driver_id for e in entries if e.driver_id not in DRIVERS_BY_ID]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNKNOWN_DRIVER",
                "message": f"Unknown driver ids: {', '.join(unknown)}",
                "resource": "simulations",
                "hint": "Call GET /api/drivers for the available ids.",
            },
        )


def _build_model(
    circuit_id: str,
    driver_ids: list[str],
    conditions: ConditionsSchema,
    race_laps: int | None,
    pit_loss_s: float | None,
) -> RaceModel:
    try:
        return RaceModel(
            circuit_id,
            driver_ids,
            conditions=_conditions(conditions),
            race_laps=race_laps,
            pit_loss_s=pit_loss_s,
        )
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CIRCUIT_NOT_FOUND",
                "message": f"No circuit with id {circuit_id!r}",
                "resource": f"circuits/{circuit_id}",
                "hint": "Call GET /api/circuits for the available ids.",
            },
        )


@router.post("/race")
def simulate_race(request: RaceSimulationRequest) -> dict:
    """
    Run one race synchronously.

    A single race takes tens of milliseconds, so there is no job machinery
    here: the result comes straight back. Reproducible for a fixed seed.
    """
    _validate_drivers(request.entries)
    entries = request.entries or []
    driver_ids = [e.driver_id for e in entries] or [d.id for d in DRIVERS]

    model = _build_model(
        request.circuit_id,
        driver_ids,
        request.conditions,
        request.race_laps,
        request.pit_loss_s,
    )

    if entries:
        race_entries = [
            RaceEntry(
                driver_id=e.driver_id,
                grid_position=e.grid_position,
                starting_compound=e.starting_compound,
                planned_stops=[(s.lap, s.compound) for s in e.stops],
            )
            for e in entries
        ]
    else:
        race_entries = default_entries(model)

    for entry in race_entries:
        for lap, _ in entry.planned_stops:
            if lap >= model.race_laps:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "INVALID_STRATEGY",
                        "message": (
                            f"{entry.driver_id} has a stop scheduled on lap {lap}, "
                            f"but the race is {model.race_laps} laps"
                        ),
                        "resource": "simulations/race",
                        "hint": "Stops must fall strictly before the final lap.",
                    },
                )

    result = RaceSimulator(
        model,
        race_entries,
        seed=request.seed,
        safety_car_probability=request.safety_car_probability,
        enable_safety_car=request.enable_safety_car,
        enable_reliability=request.enable_reliability,
    ).run()
    return result.as_dict()


@router.post("/monte-carlo", response_model=JobProgress)
def start_monte_carlo(request: MonteCarloRequest) -> JobProgress:
    """
    Start a Monte Carlo ensemble as a background job.

    Returns immediately with a job id. Poll `GET /api/simulations/jobs/{id}`
    for progress and `GET /api/simulations/jobs/{id}/result` for the outcome.
    Ten thousand races take roughly two seconds, which is long enough that
    holding the request open would block a worker and show the user nothing.
    """
    _validate_drivers(request.entries)
    entries = request.entries or []
    driver_ids = [e.driver_id for e in entries] or [d.id for d in DRIVERS]

    model = _build_model(
        request.circuit_id,
        driver_ids,
        request.conditions,
        request.race_laps,
        request.pit_loss_s,
    )

    if entries:
        # The engine takes the grid from the order of the plans.
        entries = sorted(entries, key=lambda e: e.grid_position)
        plans = [
            StrategyPlan(
                driver_id=e.driver_id,
                starting_compound=e.starting_compound,
                stops=[(s.lap, s.compound) for s in e.stops],
                stop_window_laps=request.stop_window_laps,
            )
            for e in entries
        ]
    else:
        plans = [
            StrategyPlan(
                driver_id=d,
                starting_compound="MEDIUM",
                stops=[(default_stop_lap(model.race_laps, i), "HARD")],
                stop_window_laps=request.stop_window_laps,
            )
            for i, d in enumerate(driver_ids)
        ]

    engine = MonteCarloEngine(
        model,
        plans,
        seed=request.seed,
        safety_car_probability=request.safety_car_probability,
        enable_reliability=request.enable_reliability,
    )

    job = registry.create("MONTE_CARLO", total=request.n_simulations)
    job.message = f"Preparing {request.n_simulations:,} simulations"

    def work(current: Job):
        def progress(fraction: float) -> None:
            report_progress(
                current,
                fraction,
                completed=int(fraction * request.n_simulations),
                message=(
                    f"{int(fraction * request.n_simulations):,} / "
                    f"{request.n_simulations:,} races"
                ),
            )

        result = engine.run(request.n_simulations, progress_callback=progress)
        payload = result.as_dict()
        if request.focus_driver_id:
            payload["focus_driver_id"] = request.focus_driver_id
        return payload

    registry.submit(job, work)
    return JobProgress(**job.as_progress())


def _pit_wall(request: PitWallRequest) -> tuple[PitWall, list[tuple[int, str]]]:
    if request.driver_id not in DRIVERS_BY_ID:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "DRIVER_NOT_FOUND",
                "message": f"No driver with id {request.driver_id!r}",
                "resource": "simulations/pit-wall",
                "hint": "Call GET /api/drivers for the available ids.",
            },
        )
    model = _build_model(
        request.circuit_id,
        [d.id for d in DRIVERS],
        request.conditions,
        request.race_laps,
        None,
    )
    stops = [(s.lap, s.compound) for s in request.stops]
    if stops and stops[-1][0] >= model.race_laps:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_STRATEGY",
                "message": f"A stop on lap {stops[-1][0]} is too late in a {model.race_laps}-lap race",
                "resource": "simulations/pit-wall",
                "hint": "Stops must fall strictly before the final lap.",
            },
        )
    wall = PitWall(
        model,
        request.driver_id,
        grid_position=request.grid_position,
        starting_compound=request.starting_compound,
        seed=request.seed,
    )
    return wall, stops


@router.post("/pit-wall")
def run_pit_wall(request: PitWallRequest) -> dict:
    """
    Run a race with one driver's pit stops chosen by the caller.

    Call again with one more stop to make a decision mid-race: every lap before
    the new stop comes back identical, so a client can carry on from where it was.
    """
    wall, stops = _pit_wall(request)
    return {
        **wall.run(stops).as_dict(),
        "pit_loss_s": round(wall.pit_loss_s(under_safety_car=False), 2),
        "safety_car_pit_loss_s": round(wall.pit_loss_s(under_safety_car=True), 2),
    }


@router.post("/pit-wall/debrief", response_model=PitWallDebriefSchema)
def debrief_pit_wall(request: PitWallRequest) -> PitWallDebriefSchema:
    """
    Compare the caller's strategy with every one-stop alternative.

    Each alternative is a full race under the same luck: the same safety cars,
    failures and rivals' plans.
    """
    wall, stops = _pit_wall(request)
    return PitWallDebriefSchema(**wall.debrief(stops))


@router.post("/season", response_model=JobProgress)
def start_season(request: SeasonRequest) -> JobProgress:
    """Start a championship simulation as a background job."""
    known = {c.id for c in ALL_CIRCUITS}
    calendar = request.calendar or [c.id for c in ALL_CIRCUITS] * 2
    unknown = sorted(set(calendar) - known)
    if unknown:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CIRCUIT_NOT_FOUND",
                "message": f"No circuit with id {', '.join(unknown)}",
                "resource": "simulations/season",
                "hint": "Call GET /api/circuits for the available ids.",
            },
        )
    job = registry.create("SEASON", total=len(calendar))
    job.message = f"Preparing {request.n_seasons:,} seasons"

    def work(current: Job) -> dict:
        def progress(rounds_done: int) -> None:
            report_progress(
                current,
                rounds_done / len(calendar),
                completed=rounds_done,
                message=f"Round {rounds_done} of {len(calendar)}",
            )

        return simulate_season(
            calendar,
            n_seasons=request.n_seasons,
            seed=request.seed,
            uncertainty=request.uncertainty,
            on_round=progress,
            cancelled=current.cancelled,
        )

    registry.submit(job, work)
    return JobProgress(**job.as_progress())


@router.get("/jobs", response_model=list[JobProgress])
def list_jobs(limit: int = 20) -> list[JobProgress]:
    return [JobProgress(**job.as_progress()) for job in registry.list(limit=limit)]


@router.get("/jobs/{job_id}", response_model=JobProgress)
def get_job(job_id: str) -> JobProgress:
    job = registry.get(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "JOB_NOT_FOUND",
                "message": f"No job with id {job_id}",
                "resource": f"simulations/jobs/{job_id}",
                "hint": "Jobs are retained for one hour after completion.",
            },
        )
    return JobProgress(**job.as_progress())


@router.get("/jobs/{job_id}/result")
def get_job_result(job_id: str) -> dict:
    job = registry.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "JOB_NOT_FOUND"})
    if job.status == "FAILED":
        raise HTTPException(
            status_code=500,
            detail={
                "code": "SIMULATION_FAILED",
                "message": job.error or "The simulation failed",
                "resource": f"simulations/jobs/{job_id}",
                "hint": "Check the request parameters and try again.",
            },
        )
    if job.status != "COMPLETE":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "JOB_NOT_COMPLETE",
                "message": f"Job is {job.status.lower()} ({job.progress:.0%})",
                "resource": f"simulations/jobs/{job_id}",
                "hint": "Poll the job endpoint until status is COMPLETE.",
            },
        )
    return job.result


@router.delete("/jobs/{job_id}", response_model=JobProgress)
def cancel_job(job_id: str) -> JobProgress:
    job = registry.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "JOB_NOT_FOUND"})
    registry.cancel(job_id)
    return JobProgress(**job.as_progress())
