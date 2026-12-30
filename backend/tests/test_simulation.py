"""
Tests for the race simulation and strategy engines.

The two properties that matter most here are *reproducibility* (a fixed seed
must produce an identical race, or nothing can be debugged) and *agreement*
between the single-race engine and the vectorised Monte Carlo engine (they
share a physics model, so they must not disagree in expectation).
"""

from __future__ import annotations

import numpy as np
import pytest

from app.data.entrants import DRIVERS, TEAMS, teammate_of
from app.simulation.monte_carlo import MonteCarloEngine, StrategyPlan
from app.simulation.race_engine import RaceEntry, RaceSimulator, default_entries
from app.simulation.race_model import Conditions, RaceModel
from app.strategy.engine import StrategyConstraints, StrategyEngine

ALL_DRIVER_IDS = [d.id for d in DRIVERS]


@pytest.fixture(scope="module")
def model() -> RaceModel:
    return RaceModel("silverstone", ALL_DRIVER_IDS)


@pytest.fixture(scope="module")
def short_model() -> RaceModel:
    """A short race keeps the Monte Carlo tests fast without changing physics."""
    return RaceModel("monza", ALL_DRIVER_IDS, race_laps=20)


# --------------------------------------------------------------------------
# Race model
# --------------------------------------------------------------------------


def test_fuel_burns_down_over_the_race(model: RaceModel):
    assert model.fuel_mass_at_lap(1) > model.fuel_mass_at_lap(model.race_laps)
    assert model.fuel_mass_at_lap(model.race_laps) >= 0.0


def test_starting_fuel_respects_tank_capacity(model: RaceModel):
    """The car cannot start a race carrying more fuel than the tank holds."""
    from app.models.parameters import REFERENCE_CAR

    assert model.starting_fuel_kg <= REFERENCE_CAR.fuel_capacity_kg + 1e-9


def test_track_evolution_is_monotonic(model: RaceModel):
    """Rubber goes down over a race; the grip credit must never reverse."""
    values = [model.track_evolution_s(lap) for lap in range(1, model.race_laps + 1)]
    assert all(b >= a - 1e-12 for a, b in zip(values, values[1:]))
    assert values[0] == pytest.approx(0.0, abs=1e-9)


def test_clean_lap_time_worsens_with_tyre_age(model: RaceModel):
    fresh = model.clean_lap_time_s(ALL_DRIVER_IDS[0], 20, "MEDIUM", 2)
    worn = model.clean_lap_time_s(ALL_DRIVER_IDS[0], 20, "MEDIUM", 30)
    assert worn > fresh


def test_dirty_air_costs_time_when_very_close(model: RaceModel):
    """
    Below roughly 0.6 s the dirty-air penalty must outweigh the DRS gain.

    That non-monotonicity is the mechanism behind a DRS train, so it is a
    deliberate model behaviour rather than an accident.
    """
    very_close = model.traffic_delta_s(0.2, drs_enabled=True)
    comfortable = model.traffic_delta_s(0.9, drs_enabled=True)
    assert very_close > 0
    assert very_close > comfortable


def test_no_traffic_effect_in_clear_air(model: RaceModel):
    assert model.traffic_delta_s(5.0, drs_enabled=True) == 0.0


def test_overtaking_is_harder_at_monaco_than_monza():
    """The circuit difficulty factor must dominate raw pace advantage."""
    monaco = RaceModel("monaco", ALL_DRIVER_IDS[:2])
    monza = RaceModel("monza", ALL_DRIVER_IDS[:2])
    assert monaco.overtake_probability(1.0, 1.0) < monza.overtake_probability(1.0, 1.0)


def test_overtake_probability_rises_with_pace_advantage(model: RaceModel):
    assert model.overtake_probability(1.5, 1.0) > model.overtake_probability(0.2, 1.0)


def test_pit_stop_is_cheaper_behind_the_safety_car(model: RaceModel):
    assert model.pit_stop_loss_s(under_safety_car=True) < model.pit_stop_loss_s(False)


# --------------------------------------------------------------------------
# Single race
# --------------------------------------------------------------------------


def test_race_is_reproducible_for_a_fixed_seed(model: RaceModel):
    """
    The single most important property in the whole simulation stack.

    Without it nothing downstream can be debugged, and a "what changed?"
    question becomes unanswerable.
    """
    first = RaceSimulator(model, default_entries(model), seed=7).run()
    second = RaceSimulator(model, default_entries(model), seed=7).run()

    assert [r.driver_id for r in first.results] == [r.driver_id for r in second.results]
    assert first.results[0].total_time_s == second.results[0].total_time_s
    assert len(first.events) == len(second.events)
    assert first.fastest_lap_s == second.fastest_lap_s


def test_different_seeds_produce_different_races(model: RaceModel):
    a = RaceSimulator(model, default_entries(model), seed=1).run()
    b = RaceSimulator(model, default_entries(model), seed=2).run()
    assert a.results[0].total_time_s != b.results[0].total_time_s


def test_race_produces_a_complete_result(model: RaceModel):
    race = RaceSimulator(model, default_entries(model), seed=3).run()

    assert len(race.results) == len(ALL_DRIVER_IDS)
    positions = sorted(r.finishing_position for r in race.results)
    assert positions == list(range(1, len(ALL_DRIVER_IDS) + 1))
    # One record per running driver per lap.
    assert len(race.lap_records) == race.race_laps * len(ALL_DRIVER_IDS)
    assert race.results[0].gap_to_winner_s == pytest.approx(0.0)


def test_gaps_are_ordered_by_finishing_position(model: RaceModel):
    race = RaceSimulator(model, default_entries(model), seed=11).run()
    finishers = [r for r in race.results if r.status == "FINISHED"]
    gaps = [r.gap_to_winner_s for r in finishers]
    assert gaps == sorted(gaps)


def test_stints_cover_the_full_race_distance(model: RaceModel):
    race = RaceSimulator(model, default_entries(model), seed=5).run()
    for result in race.results:
        if result.status != "FINISHED":
            continue
        assert sum(stint.laps for stint in result.stints) == race.race_laps


def test_pit_stops_change_compound(model: RaceModel):
    race = RaceSimulator(model, default_entries(model), seed=5).run()
    stops = [stop for result in race.results for stop in result.pit_stops]
    assert stops, "the default entry list plans a stop for every car"
    for stop in stops:
        assert stop.from_compound != stop.to_compound
        assert stop.total_loss_s > 0


def test_disabling_hazards_removes_them(model: RaceModel):
    race = RaceSimulator(
        model,
        default_entries(model),
        seed=9,
        enable_safety_car=False,
        enable_reliability=False,
    ).run()
    assert race.safety_car_periods == []
    assert all(result.status == "FINISHED" for result in race.results)


def test_safety_car_bunches_the_field():
    """
    A deployment must compress the spread between leader and last car.

    Measured across the first period only, and over a race long enough for the
    field to have spread out before it arrives -- comparing against lap 1, when
    everyone is still nose to tail, would prove nothing.
    """
    model = RaceModel("monaco", ALL_DRIVER_IDS, race_laps=50)
    race = RaceSimulator(
        model,
        default_entries(model),
        seed=4,
        safety_car_probability=0.9,
        enable_reliability=False,
    ).run()
    assert race.safety_car_periods

    period = next(p for p in race.safety_car_periods if p.start_lap > 8)
    before = [r for r in race.lap_records if r.lap == period.start_lap - 1]
    after = [r for r in race.lap_records if r.lap == period.end_lap]
    spread_before = max(r.gap_to_leader_s for r in before)
    spread_after = max(r.gap_to_leader_s for r in after)
    assert spread_after < spread_before


def test_grid_position_penalty_applies(model: RaceModel):
    """Starting further back must cost time on lap one, all else equal."""
    entries = [
        RaceEntry(driver_id=ALL_DRIVER_IDS[0], grid_position=1, starting_compound="MEDIUM"),
        RaceEntry(driver_id=ALL_DRIVER_IDS[1], grid_position=10, starting_compound="MEDIUM"),
    ]
    small = RaceModel("silverstone", [ALL_DRIVER_IDS[0], ALL_DRIVER_IDS[1]], race_laps=5)
    race = RaceSimulator(
        small, entries, seed=2, enable_safety_car=False, enable_reliability=False
    ).run()
    lap_one = {r.driver_id: r for r in race.lap_records if r.lap == 1}
    assert (
        lap_one[ALL_DRIVER_IDS[1]].cumulative_time_s
        > lap_one[ALL_DRIVER_IDS[0]].cumulative_time_s
    )


# --------------------------------------------------------------------------
# Monte Carlo
# --------------------------------------------------------------------------


def _plans(model: RaceModel) -> list[StrategyPlan]:
    mid = model.race_laps // 2
    return [
        StrategyPlan(driver_id=d, starting_compound="MEDIUM", stops=[(mid, "HARD")])
        for d in model.driver_ids
    ]


def test_monte_carlo_is_reproducible(short_model: RaceModel):
    plans = _plans(short_model)
    a = MonteCarloEngine(short_model, plans, seed=13).run(200)
    b = MonteCarloEngine(short_model, plans, seed=13).run(200)
    assert a.win_probability == b.win_probability
    assert np.array_equal(a.finishing_positions, b.finishing_positions)


def test_win_probabilities_sum_to_one(short_model: RaceModel):
    """Exactly one car wins each race, so the probabilities must be a partition."""
    result = MonteCarloEngine(short_model, _plans(short_model), seed=21).run(500)
    assert sum(result.win_probability.values()) == pytest.approx(1.0, abs=1e-9)


def test_probabilities_are_nested(short_model: RaceModel):
    """Winning implies a podium implies points. The ordering cannot invert."""
    result = MonteCarloEngine(short_model, _plans(short_model), seed=22).run(400)
    for driver_id in result.driver_ids:
        assert result.win_probability[driver_id] <= result.podium_probability[driver_id] + 1e-9
        assert result.podium_probability[driver_id] <= result.top5_probability[driver_id] + 1e-9
        assert result.top5_probability[driver_id] <= result.top10_probability[driver_id] + 1e-9


def test_position_distributions_are_normalised(short_model: RaceModel):
    result = MonteCarloEngine(short_model, _plans(short_model), seed=23).run(300)
    for driver_id in result.driver_ids:
        assert sum(result.position_distribution[driver_id]) == pytest.approx(1.0, abs=1e-6)


def test_every_position_is_assigned_exactly_once_per_race(short_model: RaceModel):
    """A finishing order is a permutation; duplicated positions are a real bug."""
    result = MonteCarloEngine(short_model, _plans(short_model), seed=24).run(50)
    n_drivers = len(result.driver_ids)
    for row in result.finishing_positions:
        assert sorted(row.tolist()) == list(range(1, n_drivers + 1))


def test_safety_car_rate_matches_the_configured_probability(short_model: RaceModel):
    """
    The per-lap hazard is derived so the per-race rate is preserved exactly.

    This test is what keeps that conversion honest across different race
    lengths -- getting it wrong would make short races safer than long ones.
    """
    target = 0.4
    result = MonteCarloEngine(
        short_model, _plans(short_model), seed=31, safety_car_probability=target
    ).run(4000)
    assert result.safety_car_rate == pytest.approx(target, abs=0.03)


def test_no_safety_car_when_probability_is_zero(short_model: RaceModel):
    result = MonteCarloEngine(
        short_model, _plans(short_model), seed=32, safety_car_probability=0.0
    ).run(200)
    assert result.safety_car_rate == 0.0


def test_retirements_do_not_shorten_safety_car_races(model: RaceModel):
    """A retired car's stopped clock must not become the safety car's leader."""

    def run(reliability: bool):
        return MonteCarloEngine(
            model,
            _plans(model),
            seed=3,
            safety_car_probability=0.95,
            enable_reliability=reliability,
        ).run(1500)

    with_retirements, without = run(True), run(False)
    for driver in ALL_DRIVER_IDS:
        assert with_retirements.expected_race_time_s[driver] == pytest.approx(
            without.expected_race_time_s[driver], rel=0.02
        )
        assert with_retirements.race_time_p10_s[driver] == pytest.approx(
            without.race_time_p10_s[driver], rel=0.02
        )


@pytest.mark.parametrize("laps", [(20, 24), (49, 51), (2, 3), (24, 20)])
def test_close_pit_stops_are_never_lost(model: RaceModel, laps: tuple[int, int]):
    plans = [
        StrategyPlan(d, "SOFT", [(laps[0], "HARD"), (laps[1], "MEDIUM")], stop_window_laps=10)
        for d in ALL_DRIVER_IDS
    ]
    engine = MonteCarloEngine(model, plans, seed=1)
    stops, _ = engine._draw_stop_schedule(np.random.default_rng(1), 5000)
    assert (stops[:, :, 0] < stops[:, :, 1]).all()
    assert stops.min() >= 1 and stops.max() <= model.race_laps - 1


def test_reliability_can_be_disabled(short_model: RaceModel):
    result = MonteCarloEngine(
        short_model, _plans(short_model), seed=33, enable_reliability=False
    ).run(200)
    assert all(value == 0.0 for value in result.dnf_probability.values())


def test_faster_car_wins_more_often(short_model: RaceModel):
    """A sanity check that pace actually propagates into outcomes."""
    result = MonteCarloEngine(short_model, _plans(short_model), seed=41).run(1500)
    by_pace = sorted(
        short_model.driver_ids, key=lambda d: short_model.pace[d].base_lap_time_s
    )
    fastest, slowest = by_pace[0], by_pace[-1]
    assert result.win_probability[fastest] > result.win_probability[slowest]
    assert result.expected_position[fastest] < result.expected_position[slowest]


def test_monte_carlo_agrees_with_the_single_race_engine():
    """
    The two engines share a physics model, so they must agree in expectation.

    The single race is one sample; the ensemble mean of the leader's race time
    should sit close to it. A large divergence means the engines have drifted
    apart -- exactly the failure this whole test exists to catch.
    """
    model = RaceModel("monza", ALL_DRIVER_IDS, race_laps=25)
    entries = [
        RaceEntry(
            driver_id=d,
            grid_position=i + 1,
            starting_compound="MEDIUM",
            planned_stops=[(12, "HARD")],
        )
        for i, d in enumerate(ALL_DRIVER_IDS)
    ]
    plans = [
        StrategyPlan(driver_id=d, starting_compound="MEDIUM", stops=[(12, "HARD")], stop_window_laps=0)
        for d in ALL_DRIVER_IDS
    ]

    # Safety cars are switched off on both sides. They are modelled
    # identically in the two engines, but a single race either gets one or does
    # not, and one deployment moves a 25-lap race time by minutes -- which would
    # swamp the physics agreement this test exists to check.
    single = RaceSimulator(
        model, entries, seed=99, enable_reliability=False, enable_safety_car=False
    ).run()
    ensemble = MonteCarloEngine(
        model, plans, seed=99, enable_reliability=False, safety_car_probability=0.0
    ).run(600)

    leader = single.results[0].driver_id
    single_time = single.results[0].total_time_s
    ensemble_time = ensemble.expected_race_time_s[leader]

    # Within 2% over a 25-lap race is close agreement for two independent
    # implementations of the same model.
    assert ensemble_time == pytest.approx(single_time, rel=0.02)


# --------------------------------------------------------------------------
# Strategy engine
# --------------------------------------------------------------------------


def test_stint_cost_table_is_cumulative_and_increasing(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    table = engine.stint_cost_table("MEDIUM")
    assert table[0] == 0.0
    assert np.all(np.diff(table) > 0)


def test_generated_strategies_cover_the_race_distance(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategies = engine.generate(StrategyConstraints(min_stops=1, max_stops=3))
    assert strategies
    for strategy in strategies:
        assert sum(stint.laps for stint in strategy.stints) == model.race_laps


def test_strategies_are_ranked_by_cost(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategies = engine.generate(StrategyConstraints(min_stops=1, max_stops=3))
    costs = [s.relative_cost_s for s in strategies]
    assert costs == sorted(costs)


def test_two_compound_rule_is_enforced(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategies = engine.generate(
        StrategyConstraints(min_stops=1, max_stops=2, require_two_compounds=True)
    )
    for strategy in strategies:
        assert len(set(strategy.compounds)) >= 2


def test_stint_bounds_are_respected(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategies = engine.generate(
        StrategyConstraints(min_stops=1, max_stops=3, min_stint_laps=10, max_stint_laps=25)
    )
    assert strategies
    for strategy in strategies:
        for stint in strategy.stints:
            assert 10 <= stint.laps <= 25


def test_dynamic_program_finds_the_true_optimum(model: RaceModel):
    """
    The DP result must beat every brute-forced split of the same sequence.

    This is the test that justifies calling the optimiser exact rather than a
    heuristic: it checks the DP against an exhaustive search for a two-stint
    plan, where exhaustive enumeration is still cheap.
    """
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    compounds = ["SOFT", "MEDIUM"]
    constraints = StrategyConstraints(min_stint_laps=6, max_stint_laps=45)
    optimal = engine.evaluate(compounds, constraints=constraints)

    soft = engine.stint_cost_table("SOFT")
    medium = engine.stint_cost_table("MEDIUM")
    best_brute = float("inf")
    for first in range(6, min(45, model.race_laps - 6) + 1):
        second = model.race_laps - first
        if not 6 <= second <= 45:
            continue
        best_brute = min(best_brute, float(soft[first] + medium[second]))

    assert optimal.tyre_cost_s == pytest.approx(best_brute, rel=1e-9)


def test_more_stops_reduce_tyre_cost_but_add_pit_cost(model: RaceModel):
    """The core strategic trade must be present and correctly signed."""
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategies = engine.generate(StrategyConstraints(min_stops=1, max_stops=3))
    by_stops: dict[int, float] = {}
    for strategy in strategies:
        current = by_stops.get(strategy.n_stops)
        if current is None or strategy.tyre_cost_s < current:
            by_stops[strategy.n_stops] = strategy.tyre_cost_s
    assert by_stops[3] < by_stops[2] < by_stops[1]


def test_higher_degradation_favours_more_stops(model: RaceModel):
    """
    Doubling degradation must not make the optimal plan stop *less* often.

    A monotonic relationship rather than a specific count, because the exact
    crossover depends on pit loss and circuit severity.
    """
    from copy import copy

    gentle = StrategyEngine(model, ALL_DRIVER_IDS[0])
    baseline = gentle.generate(StrategyConstraints(min_stops=1, max_stops=3))[0]

    harsh_model = copy(model)
    harsh_model._tyre_models = {}
    original = model.tyre_model

    def harsher(compound: str, driver_id: str | None = None):
        from dataclasses import replace as dc_replace

        from app.models.tyre import TyreModel

        tyre = original(compound, driver_id)
        params = dc_replace(
            tyre.compound,
            wear_rate_per_lap=tyre.compound.wear_rate_per_lap * 3.0,
            cliff_rate_per_lap2=tyre.compound.cliff_rate_per_lap2 * 3.0,
        )
        return TyreModel(params, severity=tyre.severity, track_temp_c=tyre.track_temp_c)

    harsh_model.tyre_model = harsher  # type: ignore[method-assign]
    harsh = StrategyEngine(harsh_model, ALL_DRIVER_IDS[0])
    aggressive = harsh.generate(StrategyConstraints(min_stops=1, max_stops=3))[0]

    assert aggressive.n_stops >= baseline.n_stops


def test_infeasible_constraints_are_reported_not_crashed(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategies = engine.generate(
        StrategyConstraints(min_stops=1, max_stops=1, min_stint_laps=2, max_stint_laps=3)
    )
    assert strategies == []


def test_pinned_stop_laps_are_honoured(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategy = engine.evaluate(["SOFT", "HARD"], stop_laps=[18])
    assert strategy.feasible
    assert strategy.stints[0].laps == 18
    assert sum(stint.laps for stint in strategy.stints) == model.race_laps


def test_risk_index_is_bounded(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    for strategy in engine.generate(StrategyConstraints(min_stops=1, max_stops=3)):
        assert 0.0 <= strategy.risk_index <= 1.0


def test_best_case_brackets_expected_race_time(model: RaceModel):
    engine = StrategyEngine(model, ALL_DRIVER_IDS[0])
    strategy = engine.generate(StrategyConstraints(min_stops=1, max_stops=2))[0]
    assert strategy.best_case_s < strategy.expected_race_time_s < strategy.worst_case_s


# --------------------------------------------------------------------------
# Entry list
# --------------------------------------------------------------------------


def test_every_driver_has_a_teammate():
    for driver in DRIVERS:
        mate = teammate_of(driver.id)
        assert mate is not None
        assert mate.team_id == driver.team_id
        assert mate.id != driver.id


def test_driver_numbers_are_unique():
    numbers = [d.number for d in DRIVERS]
    assert len(set(numbers)) == len(numbers)


def test_team_performance_scales_are_ordered():
    """The constructor list is authored fastest-first; keep it that way."""
    powers = [t.power_scale for t in TEAMS]
    assert powers == sorted(powers, reverse=True)
