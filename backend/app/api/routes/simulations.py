"""Race simulation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ...data.entrants import DRIVERS, DRIVERS_BY_ID
from ...schemas.common import JobProgress
from ...schemas.simulation import (
    ConditionsSchema,
    EntrySchema,
    MonteCarloRequest,
    RaceSimulationRequest,
)
from ...simulation.jobs import Job, registry, report_progress
from ...simulation.monte_carlo import MonteCarloEngine, StrategyPlan
from ...simulation.race_engine import RaceEntry, RaceSimulator, default_entries
from ...simulation.race_model import Conditions, RaceModel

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
        mid = model.race_laps // 2
        plans = [
            StrategyPlan(
                driver_id=d,
                starting_compound="MEDIUM",
                stops=[(max(8, mid - 3 + (i % 7)), "HARD")],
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
