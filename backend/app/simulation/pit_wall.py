"""
The pit wall: one car's strategy decided by a person, everyone else's fixed.

There is no session and no half-finished race on the server. The race engine
gives every source of luck its own random stream, so re-running a race with one
more pit stop reproduces every lap before that stop exactly. A decision taken on
lap 20 is therefore just another run, and "what if I had stopped on lap 23?" is
answered under the same safety cars and the same failures.
"""

from __future__ import annotations

from ..models.parameters import DRY_COMPOUNDS
from .race_engine import RaceEntry, RaceResult, RaceSimulator, default_stop_lap
from .race_model import RaceModel

Stops = list[tuple[int, str]]


class PitWall:
    def __init__(
        self,
        model: RaceModel,
        driver_id: str,
        *,
        grid_position: int = 1,
        starting_compound: str = "MEDIUM",
        seed: int = 0,
    ) -> None:
        self.model = model
        self.driver_id = driver_id
        self.starting_compound = starting_compound
        self.seed = seed
        wet = model.conditions.is_wet
        self.compounds = ["INTERMEDIATE", "WET"] if wet else list(DRY_COMPOUNDS)
        self._rival_compounds = ("WET", "INTERMEDIATE") if wet else ("MEDIUM", "HARD")
        # Rivals line up by pace, around the chosen grid position.
        self.grid = sorted(
            (d for d in model.driver_ids if d != driver_id),
            key=lambda d: model.pace[d].base_lap_time_s,
        )
        self.grid.insert(grid_position - 1, driver_id)

    def pit_loss_s(self, *, under_safety_car: bool) -> float:
        """Expected cost of a stop: the pit lane plus an average stationary time."""
        crew = self.model.pace[self.driver_id].pit_crew_mean_s
        return self.model.pit_stop_loss_s(under_safety_car) + crew

    def _default_stops(self, compound: str) -> Stops:
        index = self.grid.index(self.driver_id)
        return [(default_stop_lap(self.model.race_laps, index), compound)]

    def run(self, stops: Stops) -> RaceResult:
        first, second = self._rival_compounds
        entries = [
            RaceEntry(
                driver_id=driver_id,
                grid_position=i + 1,
                starting_compound=self.starting_compound if mine else first,
                planned_stops=stops
                if mine
                else [(default_stop_lap(self.model.race_laps, i), second)],
            )
            for i, driver_id in enumerate(self.grid)
            for mine in [driver_id == self.driver_id]
        ]
        return RaceSimulator(self.model, entries, seed=self.seed).run()

    def _outcome(self, stops: Stops) -> dict:
        result = next(r for r in self.run(stops).results if r.driver_id == self.driver_id)
        return {
            "stops": [{"lap": lap, "compound": compound} for lap, compound in stops],
            "position": result.finishing_position,
            "total_time_s": round(result.total_time_s, 3),
            "finished": result.status == "FINISHED",
        }

    def debrief(self, stops: Stops) -> dict:
        """Score `stops` against every legal one-stop race."""
        others = [c for c in self.compounds if c != self.starting_compound]
        alternatives = [
            self._outcome([(lap, compound)])
            for compound in others
            for lap in range(2, self.model.race_laps)
        ]
        # A retired car's clock stops early, so finishing comes first.
        best = min(
            alternatives, key=lambda o: (not o["finished"], o["position"], o["total_time_s"])
        )
        default = "MEDIUM" if self.starting_compound == "HARD" else "HARD"
        return {
            "yours": self._outcome(stops),
            "used_two_compounds": any(c != self.starting_compound for _, c in stops),
            "default_plan": self._outcome(
                self._default_stops(default if default in others else others[0])
            ),
            "best_one_stop": best,
            "alternatives": alternatives,
        }
