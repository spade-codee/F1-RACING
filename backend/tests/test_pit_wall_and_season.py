"""Pit wall, championship, and the engine guarantees they rest on."""

from __future__ import annotations

import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.data.entrants import DRIVERS
from app.main import app
from app.simulation.monte_carlo import MonteCarloEngine, StrategyPlan
from app.simulation.pit_wall import PitWall
from app.simulation.race_engine import RaceSimulator, default_entries, default_stop_lap
from app.simulation.race_model import RaceModel
from app.simulation.season import POINTS, simulate_season

IDS = [d.id for d in DRIVERS]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def monza() -> RaceModel:
    return RaceModel("monza", IDS, race_laps=30)


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(12))
def test_a_pit_stop_changes_nothing_before_it_and_nobody_elses_luck(monza, seed):
    wall = PitWall(monza, IDS[3], grid_position=5, seed=seed)
    stayed, stopped = wall.run([]), wall.run([(14, "HARD")])

    def before(race):
        return [r.as_dict() for r in race.lap_records if r.lap < 14]

    def luck(race):
        retired = [(e.lap, e.driver_id) for e in race.events if e.kind == "RETIREMENT"]
        return [p.as_dict() for p in race.safety_car_periods], retired

    assert before(stayed) == before(stopped)
    assert luck(stayed) == luck(stopped)
    assert stayed.lap_records != stopped.lap_records


def test_single_race_safety_car_rate_matches_the_configured_probability():
    model = RaceModel("monza", IDS, race_laps=20)
    races = [
        RaceSimulator(
            model,
            default_entries(model),
            seed=seed,
            safety_car_probability=0.6,
            enable_reliability=False,
        ).run()
        for seed in range(1500)
    ]
    assert np.mean([bool(r.safety_car_periods) for r in races]) == pytest.approx(0.6, abs=0.04)


@pytest.mark.parametrize("race_laps", range(3, 80))
def test_default_stops_fit_any_race_length(race_laps):
    assert all(1 <= default_stop_lap(race_laps, i) < race_laps for i in range(24))


def test_short_default_race_is_accepted(client):
    body = {"circuit_id": "monza", "race_laps": 5}
    assert client.post("/api/simulations/race", json=body).status_code == 200


def test_retired_cars_score_no_points(monza):
    plans = [StrategyPlan(d, "MEDIUM", [(15, "HARD")]) for d in IDS]
    result = MonteCarloEngine(monza, plans, seed=2).run(2000)
    for d in IDS:  # ten cars, ten scoring places: only retiring costs you points
        assert result.points_probability[d] == pytest.approx(1 - result.dnf_probability[d])


def _finished_job(client, response):
    assert response.status_code == 200, response.text
    job = response.json()["job_id"]
    for _ in range(600):
        status = client.get(f"/api/simulations/jobs/{job}").json()
        if status["status"] not in ("QUEUED", "RUNNING"):
            break
        time.sleep(0.1)
    assert status["status"] == "COMPLETE", status
    return client.get(f"/api/simulations/jobs/{job}/result").json()


def test_monte_carlo_uses_grid_positions_not_list_order(client):
    entries = [
        {"driver_id": d, "grid_position": i + 1, "stops": [{"lap": 8, "compound": "HARD"}]}
        for i, d in enumerate(IDS)
    ]
    body = {"circuit_id": "monza", "race_laps": 15, "n_simulations": 200}
    results = [
        _finished_job(
            client,
            client.post("/api/simulations/monte-carlo", json={**body, "entries": order}),
        )["win_probability"]
        for order in (entries, entries[::-1])
    ]
    assert results[0] == results[1]


# --------------------------------------------------------------------------
# Pit wall
# --------------------------------------------------------------------------


def test_grid_position_is_respected(monza):
    for position in (1, 4, 10):
        wall = PitWall(monza, IDS[0], grid_position=position)
        result = next(r for r in wall.run([]).results if r.driver_id == IDS[0])
        assert result.grid_position == position


def test_debrief_scores_the_same_race_the_player_saw(client):
    body = {
        "circuit_id": "monza",
        "driver_id": IDS[2],
        "race_laps": 20,
        "grid_position": 6,
        "stops": [{"lap": 9, "compound": "HARD"}],
        "seed": 7,
    }
    race = client.post("/api/simulations/pit-wall", json=body).json()
    debrief = client.post("/api/simulations/pit-wall/debrief", json=body).json()
    mine = next(r for r in race["results"] if r["driver_id"] == IDS[2])
    assert debrief["yours"]["position"] == mine["finishing_position"]
    assert debrief["used_two_compounds"] is True
    assert len(debrief["alternatives"]) == 2 * 18  # two compounds, laps 2 to 19
    assert debrief["yours"] in debrief["alternatives"]
    assert debrief["best_one_stop"]["position"] <= debrief["yours"]["position"]
    assert race["safety_car_pit_loss_s"] < race["pit_loss_s"]


@pytest.mark.parametrize(
    "change, status",
    [
        ({"driver_id": "nobody"}, 404),
        ({"circuit_id": "nowhere"}, 404),
        ({"stops": [{"lap": 20, "compound": "HARD"}]}, 422),
        ({"stops": [{"lap": 9, "compound": "HARD"}, {"lap": 9, "compound": "SOFT"}]}, 422),
    ],
)
def test_pit_wall_rejects_bad_requests(client, change, status):
    body = {"circuit_id": "monza", "driver_id": IDS[0], "race_laps": 20, **change}
    response = client.post("/api/simulations/pit-wall", json=body)
    assert response.status_code == status
    assert {"code", "message"} <= response.json()["detail"].keys()


# --------------------------------------------------------------------------
# Championship
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def season() -> dict:
    return simulate_season(["monza", "monaco", "spa"], n_seasons=1500, seed=4)


def test_exactly_one_champion_per_season(season):
    for table in (season["drivers"], season["teams"]):
        assert sum(row["title_probability"] for row in table.values()) == pytest.approx(1)
        for row in table.values():
            assert sum(row["position_distribution"]) == pytest.approx(1)
            assert row["points_p10"] <= row["expected_points"] <= row["points_p90"]


def test_points_add_up(season):
    drivers = sum(row["expected_points"] for row in season["drivers"].values())
    teams = sum(row["expected_points"] for row in season["teams"].values())
    assert drivers == pytest.approx(teams, abs=1)
    assert drivers <= 3 * POINTS.sum()  # less whatever retirements leave unclaimed
    last = season["rounds"][-1]["expected_points"]
    for driver, row in season["drivers"].items():
        assert last[driver] == pytest.approx(row["expected_points"], abs=0.11)


def test_the_title_can_only_become_more_settled(season):
    decided = [r["decided_probability"] for r in season["rounds"]]
    assert decided == sorted(decided)
    assert decided[0] == 0.0 and decided[-1] == 1.0


def test_closest_season_is_consistent(season):
    closest = season["closest_season"]
    gap = closest["champion_points"][-1] - closest["runner_up_points"][-1]
    assert gap == closest["margin"] >= 0
    assert closest["margin"] <= season["average_margin"]


def test_seasons_are_reproducible_and_uncertainty_opens_them_up(season):
    def favourite(uncertainty):
        result = simulate_season(["monza"] * 4, n_seasons=800, seed=1, uncertainty=uncertainty)
        return max(row["title_probability"] for row in result["drivers"].values())

    assert season == simulate_season(["monza", "monaco", "spa"], n_seasons=1500, seed=4)
    assert favourite(0.0) > favourite(2.0)


def test_season_job_over_http(client):
    body = {"calendar": ["monza", "spa"], "n_seasons": 100}
    result = _finished_job(client, client.post("/api/simulations/season", json=body))
    assert [r["circuit_id"] for r in result["rounds"]] == ["monza", "spa"]
    bad = client.post("/api/simulations/season", json={"calendar": ["mars"]})
    assert bad.status_code == 404
