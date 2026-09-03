"""
Race Intelligence API.

FastAPI application entry point. Run with:

    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import circuits, drivers, engineer, simulations, strategies
from .config import get_settings
from .data.provider import DataNotAvailable, available_providers, get_provider

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Startup and shutdown.

    Circuit geometry is integrated and every reference lap solved on startup so
    the first request does not pay for it. It is about half a second of work
    for the whole library and makes the difference between a dashboard that
    appears instantly and one that stalls on first paint.
    """
    from .data.circuits.loader import list_circuits
    from .db.session import init_db

    try:
        init_db()
    except Exception as exc:  # noqa: BLE001 - the app is useful without the DB
        print(f"[startup] database unavailable, continuing without it: {exc}")

    started = time.perf_counter()
    loaded = list_circuits()
    elapsed = time.perf_counter() - started
    print(
        f"[startup] {len(loaded)} circuits integrated and solved in {elapsed * 1000:.0f} ms"
    )

    # Warm the per-driver pace cache on a background thread.
    #
    # Setting up a race solves one full lap per driver, which is ~8 s for a
    # ten-car field the first time and ~60 ms once cached. Doing that work
    # lazily means whoever opens the dashboard first pays for it; doing it
    # synchronously here would delay the server accepting connections. A daemon
    # thread gets both: the API is available immediately and the cache fills
    # underneath it.
    def warm_driver_pace() -> None:
        from .data.entrants import DRIVERS
        from .simulation.race_model import _solve_driver_base_pace

        begin = time.perf_counter()
        count = 0
        for circuit in loaded:
            for driver in DRIVERS:
                try:
                    _solve_driver_base_pace(circuit.id, driver.id, 24.0, False)
                    count += 1
                except Exception:  # noqa: BLE001 - warming is best-effort
                    pass
        print(
            f"[startup] warmed {count} driver/circuit lap solves in "
            f"{time.perf_counter() - begin:.1f} s"
        )

    threading.Thread(target=warm_driver_pace, name="warm-pace", daemon=True).start()
    yield


app = FastAPI(
    title="Race Intelligence API",
    version=settings.api_version,
    description=(
        "Motorsport simulation, strategy and telemetry platform.\n\n"
        "**Data honesty**: every response carries a provenance label. "
        "`MODEL_OUTPUT` means a deterministic physical model computed it, "
        "`SIMULATED` means a stochastic simulation produced it, `ESTIMATED` "
        "means a hand-authored parameter, and `PUBLIC` means published "
        "reference material. Nothing here is real Formula 1 team data, and "
        "the drivers and constructors are fictional."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------
# Error handling -- every failure returns the same structured shape
# --------------------------------------------------------------------------


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    """
    Turn Pydantic validation errors into the platform's error shape.

    The default FastAPI body is a list of nested dicts that the frontend would
    have to special-case. This flattens it into the same {code, message,
    resource, hint} contract every other error uses, so the UI has exactly one
    error renderer.
    """
    problems = []
    for error in exc.errors():
        location = " -> ".join(str(p) for p in error.get("loc", ()) if p != "body")
        problems.append(f"{location}: {error.get('msg', 'invalid')}" if location else error.get("msg", "invalid"))
    return JSONResponse(
        status_code=422,
        content={
            "detail": {
                "code": "VALIDATION_ERROR",
                "message": "; ".join(problems) or "Request validation failed",
                "resource": request.url.path,
                "hint": "Check the request body against the API schema at /docs.",
            }
        },
    )


@app.exception_handler(DataNotAvailable)
async def data_unavailable_handler(request: Request, exc: DataNotAvailable):
    return JSONResponse(
        status_code=404,
        content={
            "detail": {
                "code": "DATA_NOT_AVAILABLE",
                "message": str(exc),
                "resource": exc.resource,
                "hint": (
                    "This data provider cannot serve that resource. Try the "
                    "synthetic provider, which is always available."
                ),
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    """
    Catch-all so an unexpected failure still returns a usable body.

    A blank 500 leaves the frontend with nothing to show; this at least names
    the exception type and the endpoint that produced it.
    """
    import traceback

    traceback.print_exc()
    return JSONResponse(
        status_code=500,
        content={
            "detail": {
                "code": "INTERNAL_ERROR",
                "message": f"{type(exc).__name__}: {exc}",
                "resource": request.url.path,
                "hint": "This is a bug. The server log has the traceback.",
            }
        },
    )


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------

API_PREFIX = "/api"

app.include_router(circuits.router, prefix=API_PREFIX)
app.include_router(drivers.router, prefix=API_PREFIX)
app.include_router(simulations.router, prefix=API_PREFIX)
app.include_router(strategies.router, prefix=API_PREFIX)
app.include_router(engineer.router, prefix=API_PREFIX)

# Telemetry is registered last: its path is /telemetry/{circuit}/{driver}/{lap},
# which would otherwise shadow the more specific /telemetry/{circuit}/compare.
from .api.routes import telemetry  # noqa: E402

app.include_router(telemetry.router, prefix=API_PREFIX)


@app.get(f"{API_PREFIX}/health", tags=["system"])
def health() -> dict:
    """Liveness plus a summary of what the platform has loaded."""
    from .data.circuits.definitions import ALL_CIRCUITS
    from .data.entrants import DRIVERS, TEAMS

    return {
        "status": "ok",
        "version": settings.api_version,
        "circuits": len(ALL_CIRCUITS),
        "drivers": len(DRIVERS),
        "teams": len(TEAMS),
        "provider": settings.default_provider,
        "max_simulations": settings.max_simulations,
    }


@app.get(f"{API_PREFIX}/providers", tags=["system"])
def providers() -> dict:
    """Which data providers exist and what each can serve."""
    return {
        "active": settings.default_provider,
        "providers": available_providers(),
    }


@app.get(f"{API_PREFIX}/model-info", tags=["system"])
def model_info() -> dict:
    """
    The model constants the platform is running with.

    Exposed so the UI can show the assumptions behind any number it displays,
    and so a reader can check that the documentation matches the code.
    """
    from .models.parameters import (
        REFERENCE_CAR,
        REFERENCE_RACE,
        REFERENCE_TYRES,
        TYRE_COMPOUNDS,
    )

    return {
        "vehicle": {
            "name": REFERENCE_CAR.name,
            "chassis_mass_kg": REFERENCE_CAR.chassis_mass_kg,
            "fuel_capacity_kg": REFERENCE_CAR.fuel_capacity_kg,
            "peak_power_w": REFERENCE_CAR.peak_power_w,
            "peak_power_hp": round(REFERENCE_CAR.peak_power_w / 745.7),
            "drag_area_m2": REFERENCE_CAR.drag_area_m2,
            "downforce_area_m2": REFERENCE_CAR.downforce_area_m2,
            "friction_lateral": REFERENCE_CAR.friction_lateral,
            "friction_longitudinal": REFERENCE_CAR.friction_longitudinal,
            "friction_ellipse_exponent": REFERENCE_CAR.friction_ellipse_exponent,
            "grip_calibration": REFERENCE_CAR.grip_calibration,
            "transient_time_constant_s": REFERENCE_CAR.transient_time_constant_s,
        },
        "tyres": {
            "minimum_grip_fraction": REFERENCE_TYRES.minimum_grip_fraction,
            "severity_exponent": REFERENCE_TYRES.severity_exponent,
            "fuel_wear_coupling": REFERENCE_TYRES.fuel_wear_coupling,
            "compounds": {
                name: {
                    "label": c.label,
                    "peak_grip_scale": c.peak_grip_scale,
                    "wear_rate_per_lap": c.wear_rate_per_lap,
                    "cliff_onset_laps": c.cliff_onset_laps,
                    "cliff_rate_per_lap2": c.cliff_rate_per_lap2,
                    "optimal_track_temp_c": c.optimal_track_temp_c,
                    "nominal_life_laps": c.nominal_life_laps,
                }
                for name, c in TYRE_COMPOUNDS.items()
            },
        },
        "race": {
            "fuel_burn_kg_per_lap_reference": REFERENCE_RACE.fuel_burn_kg_per_lap_reference,
            "stationary_time_mean_s": REFERENCE_RACE.stationary_time_mean_s,
            "dirty_air_max_loss_s": REFERENCE_RACE.dirty_air_max_loss_s,
            "drs_benefit_s": REFERENCE_RACE.drs_benefit_s,
            "safety_car_lap_time_multiplier": REFERENCE_RACE.safety_car_lap_time_multiplier,
            "base_dnf_probability_per_race": REFERENCE_RACE.base_dnf_probability_per_race,
            "track_evolution_total_s": REFERENCE_RACE.track_evolution_total_s,
        },
        "provenance_note": (
            "Every constant above is an estimate authored for this platform. "
            "None of it derives from a Formula 1 team's data."
        ),
    }


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "name": "Race Intelligence API",
        "version": settings.api_version,
        "docs": "/docs",
        "health": f"{API_PREFIX}/health",
    }
