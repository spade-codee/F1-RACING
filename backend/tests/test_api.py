"""
API contract tests.

These check the shapes the frontend depends on, the validation rules, and the
error contract. The error contract matters as much as the success paths: the
UI renders every failure through one component, which only works if every
failure returns {code, message, resource, hint}.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def _error(response) -> dict:
    """Every error body must carry the platform's structured detail."""
    detail = response.json()["detail"]
    assert isinstance(detail, dict), f"unstructured error body: {detail}"
    assert "code" in detail and "message" in detail
    return detail


# --------------------------------------------------------------------------
# System
# --------------------------------------------------------------------------


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["circuits"] == 5
    assert body["drivers"] == 10


def test_providers_describe_capabilities(client):
    body = client.get("/api/providers").json()
    names = {provider["name"] for provider in body["providers"]}
    assert {"synthetic", "historical", "public"} <= names
    synthetic = next(p for p in body["providers"] if p["name"] == "synthetic")
    assert synthetic["capabilities"]["circuits"] is True


def test_model_info_exposes_every_constant(client):
    body = client.get("/api/model-info").json()
    assert body["vehicle"]["chassis_mass_kg"] > 0
    assert "SOFT" in body["tyres"]["compounds"]
    assert body["provenance_note"]


# --------------------------------------------------------------------------
# Circuits
# --------------------------------------------------------------------------


def test_list_circuits(client):
    circuits = client.get("/api/circuits").json()
    assert len(circuits) == 5
    for circuit in circuits:
        assert circuit["length_m"] > 0
        assert circuit["corner_count"] > 0
        assert 0 <= circuit["characteristics"]["tyre_energy_index"] <= 1


def test_circuit_detail_carries_geometry_and_provenance(client):
    circuit = client.get("/api/circuits/silverstone").json()
    assert circuit["id"] == "silverstone"
    assert len(circuit["track"]) > 100
    assert len(circuit["corners"]) == 18
    assert circuit["assumptions"]["provenance"] == "MODEL_OUTPUT"
    assert circuit["assumptions"]["limitations"]

    point = circuit["track"][0]
    assert {"d", "x", "y", "speed", "throttle", "brake", "sector"} <= set(point)


def test_circuit_stride_reduces_payload(client):
    fine = client.get("/api/circuits/monza?stride=1").json()
    coarse = client.get("/api/circuits/monza?stride=4").json()
    assert len(coarse["track"]) < len(fine["track"])
    # Downsampling must not change the solved lap time.
    assert fine["reference_lap_time_s"] == coarse["reference_lap_time_s"]


def test_unknown_circuit_returns_structured_404(client):
    response = client.get("/api/circuits/nurburgring")
    assert response.status_code == 404
    detail = _error(response)
    assert detail["code"] == "CIRCUIT_NOT_FOUND"
    assert detail["hint"]


def test_validation_report(client):
    report = client.get("/api/circuits/validation").json()
    assert len(report["rows"]) == 5
    assert 0 < report["rms_relative_error"] < 0.15
    for row in report["rows"]:
        assert row["note"]


def test_elevation_profile(client):
    profile = client.get("/api/circuits/spa/elevation").json()
    assert len(profile) > 50
    assert all("gradient_pct" in point for point in profile)


def test_solve_lap_under_custom_conditions(client):
    light = client.get("/api/circuits/monza/lap?fuel_kg=5").json()
    heavy = client.get("/api/circuits/monza/lap?fuel_kg=110").json()
    assert heavy["lap_time_s"] > light["lap_time_s"]
    assert light["provenance"] == "MODEL_OUTPUT"


def test_lap_endpoint_rejects_out_of_range_fuel(client):
    response = client.get("/api/circuits/monza/lap?fuel_kg=500")
    assert response.status_code == 422
    assert _error(response)["code"] == "VALIDATION_ERROR"


# --------------------------------------------------------------------------
# Drivers
# --------------------------------------------------------------------------


def test_list_drivers(client):
    drivers = client.get("/api/drivers").json()
    assert len(drivers) == 10
    for driver in drivers:
        assert driver["coefficients"]["pace_scale"] > 0
        # There must be no composite rating anywhere in the payload.
        assert "rating" not in driver


def test_driver_detail_includes_teammate(client):
    driver = client.get("/api/drivers/l-vance").json()
    assert driver["teammate_id"]
    assert driver["team"]["power_scale"] > 0


def test_unknown_driver_returns_structured_404(client):
    response = client.get("/api/drivers/nobody")
    assert response.status_code == 404
    assert _error(response)["code"] == "DRIVER_NOT_FOUND"


def test_driver_analytics_solves_every_circuit(client):
    analytics = client.get("/api/drivers/l-vance/analytics").json()
    assert len(analytics["circuit_pace"]) == 5
    for row in analytics["circuit_pace"]:
        assert row["modelled_lap_time_s"] > 0
        assert 1 <= row["rank"] <= row["field_size"]
    assert analytics["teammate"]["delta_s"] is not None


def test_teams_endpoint(client):
    teams = client.get("/api/drivers/teams").json()
    assert len(teams) == 5
    assert all(0 < team["reliability"] <= 1 for team in teams)


# --------------------------------------------------------------------------
# Telemetry
# --------------------------------------------------------------------------


def test_telemetry_channels_are_aligned(client):
    lap = client.get("/api/telemetry/silverstone/l-vance/1").json()
    n = len(lap["distance_m"])
    for channel in (
        "speed_kph",
        "throttle_pct",
        "brake_pct",
        "gear",
        "rpm",
        "drs",
        "steering_deg",
        "lateral_g",
    ):
        assert len(lap[channel]) == n, f"{channel} is not aligned with distance"
    assert lap["assumptions"]["provenance"] == "SIMULATED"


def test_telemetry_is_deterministic(client):
    first = client.get("/api/telemetry/monza/l-vance/1").json()
    second = client.get("/api/telemetry/monza/l-vance/1").json()
    assert first["speed_kph"] == second["speed_kph"]
    assert first["lap_time_s"] == second["lap_time_s"]


def test_telemetry_gears_span_the_gearbox(client):
    lap = client.get("/api/telemetry/silverstone/l-vance/1").json()
    assert min(lap["gear"]) >= 1
    assert max(lap["gear"]) == 8


def test_telemetry_comparison_produces_a_delta(client):
    comparison = client.get(
        "/api/telemetry/silverstone/compare?driver_a=l-vance&driver_b=j-halvorsen"
    ).json()
    delta = comparison["delta"]
    assert len(delta["sectors"]) == 3
    # Sector deltas must sum to the total.
    total = sum(sector["delta_s"] for sector in delta["sectors"])
    assert total == pytest.approx(delta["total_delta_s"], abs=0.01)
    assert delta["biggest_gain_corner"] or delta["biggest_loss_corner"]


def test_comparing_a_driver_with_themselves_is_rejected(client):
    response = client.get(
        "/api/telemetry/monza/compare?driver_a=l-vance&driver_b=l-vance"
    )
    assert response.status_code == 422
    assert _error(response)["code"] == "INVALID_COMPARISON"


def test_telemetry_for_unknown_driver(client):
    response = client.get("/api/telemetry/monza/nobody/1")
    assert response.status_code == 404
    assert _error(response)["code"] == "TELEMETRY_NOT_AVAILABLE"


# --------------------------------------------------------------------------
# Simulations
# --------------------------------------------------------------------------


def test_race_simulation_returns_a_full_result(client):
    race = client.post(
        "/api/simulations/race", json={"circuit_id": "monza", "seed": 5}
    ).json()
    assert race["race_laps"] > 0
    assert len(race["results"]) == 10
    assert race["lap_records"]
    assert race["model_summary"]["pit_loss_s"] > 0


def test_race_simulation_is_reproducible_over_http(client):
    payload = {"circuit_id": "monza", "seed": 77}
    first = client.post("/api/simulations/race", json=payload).json()
    second = client.post("/api/simulations/race", json=payload).json()
    assert [r["driver_id"] for r in first["results"]] == [
        r["driver_id"] for r in second["results"]
    ]
    assert first["results"][0]["total_time_s"] == second["results"][0]["total_time_s"]


def test_race_rejects_duplicate_grid_positions(client):
    response = client.post(
        "/api/simulations/race",
        json={
            "circuit_id": "monza",
            "entries": [
                {"driver_id": "l-vance", "grid_position": 1},
                {"driver_id": "r-santos", "grid_position": 1},
            ],
        },
    )
    assert response.status_code == 422
    assert _error(response)["code"] == "VALIDATION_ERROR"


def test_race_rejects_unordered_stops(client):
    response = client.post(
        "/api/simulations/race",
        json={
            "circuit_id": "monza",
            "entries": [
                {
                    "driver_id": "l-vance",
                    "grid_position": 1,
                    "stops": [
                        {"lap": 30, "compound": "HARD"},
                        {"lap": 10, "compound": "SOFT"},
                    ],
                }
            ],
        },
    )
    assert response.status_code == 422


def test_race_rejects_a_stop_beyond_the_race(client):
    response = client.post(
        "/api/simulations/race",
        json={
            "circuit_id": "monza",
            "race_laps": 20,
            "entries": [
                {
                    "driver_id": "l-vance",
                    "grid_position": 1,
                    "stops": [{"lap": 19, "compound": "HARD"}],
                }
            ],
        },
    )
    # Lap 19 of a 20-lap race is legal; lap 20 is not.
    assert response.status_code == 200

    response = client.post(
        "/api/simulations/race",
        json={
            "circuit_id": "monza",
            "race_laps": 20,
            "entries": [
                {
                    "driver_id": "l-vance",
                    "grid_position": 1,
                    "stops": [{"lap": 25, "compound": "HARD"}],
                }
            ],
        },
    )
    assert response.status_code == 422
    assert _error(response)["code"] == "INVALID_STRATEGY"


def test_race_rejects_unknown_circuit(client):
    response = client.post("/api/simulations/race", json={"circuit_id": "nowhere"})
    assert response.status_code == 404


def test_monte_carlo_job_lifecycle(client):
    """Start a job, poll it to completion, then collect the result."""
    start = client.post(
        "/api/simulations/monte-carlo",
        json={"circuit_id": "monza", "race_laps": 15, "n_simulations": 300, "seed": 3},
    ).json()
    job_id = start["job_id"]
    assert start["status"] in ("QUEUED", "RUNNING")

    deadline = time.time() + 60
    while time.time() < deadline:
        progress = client.get(f"/api/simulations/jobs/{job_id}").json()
        if progress["status"] in ("COMPLETE", "FAILED"):
            break
        time.sleep(0.05)

    assert progress["status"] == "COMPLETE"
    assert progress["progress"] == 1.0

    result = client.get(f"/api/simulations/jobs/{job_id}/result").json()
    assert result["n_simulations"] == 300
    assert sum(result["win_probability"].values()) == pytest.approx(1.0, abs=1e-9)
    for driver_id in result["driver_ids"]:
        assert sum(result["position_distribution"][driver_id]) == pytest.approx(
            1.0, abs=1e-6
        )


def test_result_before_completion_is_a_conflict(client):
    start = client.post(
        "/api/simulations/monte-carlo",
        json={"circuit_id": "spa", "n_simulations": 20000, "seed": 3},
    ).json()
    response = client.get(f"/api/simulations/jobs/{start['job_id']}/result")
    # Either it finished between the two calls, or it must say so cleanly.
    if response.status_code != 200:
        assert response.status_code == 409
        assert _error(response)["code"] == "JOB_NOT_COMPLETE"
    client.delete(f"/api/simulations/jobs/{start['job_id']}")


def test_unknown_job_returns_404(client):
    response = client.get("/api/simulations/jobs/does-not-exist")
    assert response.status_code == 404


def test_monte_carlo_rejects_excessive_simulation_count(client):
    response = client.post(
        "/api/simulations/monte-carlo",
        json={"circuit_id": "monza", "n_simulations": 10_000_000},
    )
    assert response.status_code == 422


# --------------------------------------------------------------------------
# Strategy
# --------------------------------------------------------------------------


def test_strategy_analysis_ranks_plans(client):
    analysis = client.post(
        "/api/strategies/analyze",
        json={
            "circuit_id": "silverstone",
            "driver_id": "l-vance",
            "constraints": {"min_stops": 1, "max_stops": 3},
        },
    ).json()

    assert analysis["strategies"]
    costs = [s["relative_cost_s"] for s in analysis["strategies"]]
    assert costs == sorted(costs)
    assert analysis["strategies"][0]["delta_to_best_s"] == 0
    assert analysis["assumptions"]["provenance"] == "MODEL_OUTPUT"

    for strategy in analysis["strategies"]:
        assert sum(stint["laps"] for stint in strategy["stints"]) == analysis["race_laps"]


def test_strategy_rejects_incoherent_constraints(client):
    response = client.post(
        "/api/strategies/analyze",
        json={
            "circuit_id": "monza",
            "driver_id": "l-vance",
            "constraints": {"min_stops": 3, "max_stops": 1},
        },
    )
    assert response.status_code == 422


def test_strategy_reports_infeasibility_clearly(client):
    response = client.post(
        "/api/strategies/analyze",
        json={
            "circuit_id": "monaco",
            "driver_id": "l-vance",
            "constraints": {
                "min_stops": 1,
                "max_stops": 1,
                "min_stint_laps": 2,
                "max_stint_laps": 4,
            },
        },
    )
    assert response.status_code == 422
    detail = _error(response)
    assert detail["code"] == "NO_FEASIBLE_STRATEGY"
    assert "78" in detail["hint"] or "laps" in detail["hint"]


def test_strategy_evaluate_with_pinned_stops(client):
    strategy = client.post(
        "/api/strategies/evaluate",
        json={
            "circuit_id": "monza",
            "driver_id": "l-vance",
            "compounds": ["SOFT", "HARD"],
            "stop_laps": [20],
        },
    ).json()
    assert strategy["stints"][0]["laps"] == 20
    assert strategy["n_stops"] == 1


def test_evaluate_rejects_mismatched_stop_count(client):
    response = client.post(
        "/api/strategies/evaluate",
        json={
            "circuit_id": "monza",
            "driver_id": "l-vance",
            "compounds": ["SOFT", "HARD", "MEDIUM"],
            "stop_laps": [20],
        },
    )
    assert response.status_code == 422


def test_tyre_projection_shows_its_working(client):
    projection = client.post(
        "/api/strategies/tyre-projection",
        json={
            "circuit_id": "silverstone",
            "compound": "MEDIUM",
            "current_age_laps": 18,
            "laps_ahead": 5,
        },
    ).json()

    assert projection["projected_deficit_s"] > projection["current_deficit_s"]
    assert projection["additional_loss_s"] > 0
    assert 0 < projection["confidence"] <= 1
    # The breakdown is the whole point: every term must be present.
    for key in (
        "warmup_deficit",
        "linear_wear",
        "cliff",
        "temperature",
        "compound_offset",
        "grip_sensitivity_s_per_grip",
    ):
        assert key in projection["breakdown"]


def test_what_if_reports_scenario_deltas(client):
    response = client.post(
        "/api/strategies/what-if",
        json={
            "circuit_id": "monza",
            "driver_id": "l-vance",
            "race_laps": 20,
            "n_simulations": 120,
            "constraints": {"min_stops": 1, "max_stops": 2},
            "scenarios": [
                {"name": "SC +20%", "safety_car_probability_delta": 0.2},
                {"name": "Deg x2", "tyre_degradation_scale": 2.0},
            ],
        },
    ).json()

    assert response["baseline"]["best_strategy_label"]
    assert len(response["scenarios"]) == 2
    for scenario in response["scenarios"]:
        assert scenario["delta_vs_baseline_s"] is not None
        assert scenario["podium_delta_vs_baseline"] is not None
        assert 0 <= scenario["win_probability"] <= 1


# --------------------------------------------------------------------------
# Race engineer
# --------------------------------------------------------------------------


def test_engineer_status(client):
    status = client.get("/api/engineer/status").json()
    assert status["mode"] in ("DETERMINISTIC", "ASSISTED")
    assert status["note"]


def test_engineer_cites_computed_values(client):
    answer = client.post(
        "/api/engineer/ask",
        json={
            "circuit_id": "silverstone",
            "question": "Should we pit now?",
            "situation": {
                "driver_id": "l-vance",
                "current_lap": 24,
                "position": 2,
                "compound": "MEDIUM",
                "tyre_age": 18,
                "gap_ahead_s": 2.4,
            },
        },
    ).json()

    assert answer["intent"] == "PIT_WINDOW"
    assert answer["citations"], "an answer must say what it rests on"
    assert answer["context"]["tyre"]["degradation_rate_s_per_lap"] is not None
    assert answer["context"]["pit_window"]["pit_cost_s"] > 0

    # Every cited figure must appear in the computed context, not be invented.
    rate = answer["context"]["tyre"]["degradation_rate_s_per_lap"]
    assert f"{rate:.3f}" in answer["answer"]


@pytest.mark.parametrize(
    "question,intent",
    [
        ("Should we pit now?", "PIT_WINDOW"),
        ("How is the tyre holding up?", "TYRE_STATE"),
        ("Why are we losing pace?", "PACE_ANALYSIS"),
        ("What if a safety car comes out?", "SAFETY_CAR"),
        ("Can we undercut the car ahead?", "GAP_ANALYSIS"),
    ],
)
def test_engineer_routes_questions_to_intents(client, question, intent):
    answer = client.post(
        "/api/engineer/ask",
        json={
            "circuit_id": "monza",
            "question": question,
            "situation": {
                "driver_id": "l-vance",
                "current_lap": 20,
                "position": 3,
                "compound": "MEDIUM",
                "tyre_age": 14,
            },
        },
    ).json()
    assert answer["intent"] == intent


def test_engineer_rejects_a_lap_beyond_the_race(client):
    response = client.post(
        "/api/engineer/ask",
        json={
            "circuit_id": "monza",
            "question": "Should we pit?",
            "race_laps": 20,
            "situation": {
                "driver_id": "l-vance",
                "current_lap": 40,
                "position": 1,
                "compound": "SOFT",
                "tyre_age": 5,
            },
        },
    )
    assert response.status_code == 422
    assert _error(response)["code"] == "INVALID_SITUATION"


def test_engineer_rejects_unknown_driver(client):
    response = client.post(
        "/api/engineer/ask",
        json={
            "circuit_id": "monza",
            "question": "Should we pit?",
            "situation": {
                "driver_id": "nobody",
                "current_lap": 5,
                "position": 1,
                "compound": "SOFT",
                "tyre_age": 1,
            },
        },
    )
    assert response.status_code == 404
