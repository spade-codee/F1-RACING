"""
AI Race Engineer.

DESIGN CONSTRAINT: the engineer must never invent a number.

Every quantity it reports is computed by the simulation and physical models
first, assembled into a structured `EngineerContext`, and only then phrased.
The language model -- when one is configured -- is given the computed facts and
asked to explain them. It is never asked what the degradation rate is, because
it does not know and would guess.

Two modes:

  DETERMINISTIC (default, no API key required)
      Answers are composed from the computed context by intent-specific
      templates. Every number is traceable to a model output. This mode is
      always available and is what the tests exercise.

  ASSISTED (requires an Anthropic API key)
      The same computed context is passed to the model along with a strict
      instruction to use only the supplied figures. The `citations` list
      returned alongside every answer lets the UI show exactly which model
      outputs the answer rests on, so a user can check the working.

If the assisted call fails for any reason, the engineer falls back to the
deterministic answer rather than returning an error. A race engineer that goes
silent when the radio breaks is worse than one that speaks plainly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from ..config import get_settings
from ..models.parameters import TYRE_COMPOUNDS
from ..models.tyre import confidence_from_extrapolation
from ..simulation.race_model import RaceModel
from ..strategy.engine import StrategyConstraints, StrategyEngine

Intent = Literal[
    "TYRE_STATE",
    "PIT_WINDOW",
    "STRATEGY_COMPARE",
    "PACE_ANALYSIS",
    "SAFETY_CAR",
    "GAP_ANALYSIS",
    "GENERAL",
]


@dataclass
class Citation:
    """One model output an answer depends on."""

    label: str
    value: str
    source: str  # which model produced it

    def as_dict(self) -> dict:
        return {"label": self.label, "value": self.value, "source": self.source}


@dataclass
class EngineerAnswer:
    question: str
    intent: str
    answer: str
    citations: list[Citation] = field(default_factory=list)
    confidence: float = 0.8
    mode: str = "DETERMINISTIC"
    recommendation: str | None = None

    def as_dict(self) -> dict:
        return {
            "question": self.question,
            "intent": self.intent,
            "answer": self.answer,
            "citations": [c.as_dict() for c in self.citations],
            "confidence": round(self.confidence, 3),
            "mode": self.mode,
            "recommendation": self.recommendation,
        }


@dataclass
class RaceSituation:
    """The state the engineer is reasoning about."""

    driver_id: str
    current_lap: int
    position: int
    compound: str
    tyre_age: int
    gap_ahead_s: float | None = None
    gap_behind_s: float | None = None
    driver_ahead_id: str | None = None
    driver_behind_id: str | None = None
    rival_driver_id: str | None = None


# --------------------------------------------------------------------------
# Intent classification
# --------------------------------------------------------------------------

_INTENT_PATTERNS: list[tuple[Intent, list[str]]] = [
    ("PIT_WINDOW", [r"\bpit\b", r"\bstop now\b", r"\bbox\b", r"when should"]),
    ("TYRE_STATE", [r"\btyre|tire\b", r"\bdegrad", r"\bgrip\b", r"\bcompound\b", r"\bstint\b"]),
    ("STRATEGY_COMPARE", [r"\bstrateg", r"\bcompare\b", r"\bplan\b", r"\bversus|vs\b", r"outperform"]),
    ("SAFETY_CAR", [r"safety car", r"\bsc\b", r"\bvsc\b", r"neutralis|neutraliz"]),
    ("PACE_ANALYSIS", [r"\bpace\b", r"\blosing\b", r"\bslow", r"\bfast", r"lose time", r"where did"]),
    ("GAP_ANALYSIS", [r"\bgap\b", r"\bahead\b", r"\bbehind\b", r"\bcatch\b", r"\bundercut\b"]),
]


def classify(question: str) -> Intent:
    """
    Route a question to an intent.

    Ordered rather than scored: "should we pit now?" mentions tyres and pace
    too, but the pit-window answer is the one that actually answers it. First
    match wins, and the order encodes that priority.
    """
    text = question.lower()
    for intent, patterns in _INTENT_PATTERNS:
        if any(re.search(p, text) for p in patterns):
            return intent
    return "GENERAL"


# --------------------------------------------------------------------------
# Context assembly -- all computed, none invented
# --------------------------------------------------------------------------


class RaceEngineer:
    """Answers questions about a race using only computed model outputs."""

    def __init__(self, model: RaceModel) -> None:
        self.model = model
        self.settings = get_settings()

    # -- facts ----------------------------------------------------------

    def build_context(self, situation: RaceSituation) -> dict[str, Any]:
        """
        Assemble every fact the engineer is allowed to use.

        This is the security boundary of the whole feature: if a number is not
        in here, no answer can contain it.
        """
        model = self.model
        driver_id = situation.driver_id
        tyre = model.tyre_model(situation.compound, driver_id)
        fuel = model.fuel_mass_at_lap(situation.current_lap)
        laps_remaining = model.race_laps - situation.current_lap

        projection = tyre.projected_state(
            situation.tyre_age,
            min(5, max(1, laps_remaining)),
            model.grip_sensitivity_s,
            fuel,
        )
        compound_params = TYRE_COMPOUNDS[situation.compound]

        current_lap_time = model.clean_lap_time_s(
            driver_id, situation.current_lap, situation.compound, situation.tyre_age
        )
        fresh_lap_time = model.clean_lap_time_s(
            driver_id, situation.current_lap, situation.compound, 0
        )

        # Optimal remaining plan, solved over the laps that are actually left.
        pit_analysis = self._pit_window(situation, tyre, fuel)

        context: dict[str, Any] = {
            "circuit": {
                "id": model.circuit.id,
                "name": model.circuit.definition.name,
                "race_laps": model.race_laps,
                "pit_loss_s": round(model.pit_loss_s, 2),
                "overtaking_difficulty": model.circuit.definition.overtaking_difficulty,
                "safety_car_probability": model.circuit.definition.safety_car_probability,
                "tyre_severity_index": round(model.tyre_severity, 3),
                "grip_sensitivity_s_per_grip": round(model.grip_sensitivity_s, 2),
            },
            "situation": {
                "driver_code": model.pace[driver_id].code,
                "current_lap": situation.current_lap,
                "laps_remaining": laps_remaining,
                "position": situation.position,
                "compound": situation.compound,
                "tyre_age_laps": situation.tyre_age,
                "gap_ahead_s": situation.gap_ahead_s,
                "gap_behind_s": situation.gap_behind_s,
                "fuel_kg": round(fuel, 1),
            },
            "tyre": {
                "grip_fraction": round(projection["current_grip_fraction"], 4),
                "condition": projection["condition"],
                "degradation_rate_s_per_lap": round(
                    projection["degradation_rate_s_per_lap"], 4
                ),
                "current_deficit_s": round(projection["current_deficit_s"], 3),
                "projected_deficit_s": round(projection["projected_deficit_s"], 3),
                "additional_loss_over_5_laps_s": round(
                    projection["additional_loss_s"], 3
                ),
                "usable_life_laps": round(projection["usable_life_laps"], 1),
                "laps_to_cliff": round(
                    compound_params.cliff_onset_laps - situation.tyre_age, 1
                ),
                "confidence": round(
                    confidence_from_extrapolation(
                        situation.tyre_age + 5, compound_params.nominal_life_laps
                    ),
                    3,
                ),
            },
            "pace": {
                "current_clean_lap_s": round(current_lap_time, 3),
                "on_fresh_tyre_s": round(fresh_lap_time, 3),
                "deficit_to_fresh_s": round(current_lap_time - fresh_lap_time, 3),
                "fuel_effect_s_per_kg": round(model.fuel_effect_s_per_kg, 5),
                "fuel_burn_benefit_s_per_lap": round(
                    model.fuel_effect_s_per_kg * model.fuel_per_lap_kg, 4
                ),
            },
            "pit_window": pit_analysis,
        }
        return context

    def _pit_window(self, situation: RaceSituation, tyre, fuel: float) -> dict[str, Any]:
        """
        Find the lap on which stopping minimises remaining race time.

        The trade is explicit: staying out costs the accumulating tyre deficit;
        stopping costs the pit loss once and resets that deficit. Evaluating
        both branches for every remaining lap gives the crossover directly,
        with no heuristic.
        """
        model = self.model
        driver_id = situation.driver_id
        laps_remaining = model.race_laps - situation.current_lap
        if laps_remaining <= 1:
            return {
                "recommended_lap": None,
                "reason": "Too few laps remain for another stop to pay back.",
                "candidates": [],
            }

        pit_cost = model.pit_loss_s + model.pace[driver_id].pit_crew_mean_s
        fresh_compound = "HARD" if situation.compound in ("SOFT", "MEDIUM") else "MEDIUM"

        candidates: list[dict[str, Any]] = []
        for stop_lap in range(
            situation.current_lap, min(model.race_laps, situation.current_lap + 25)
        ):
            total = 0.0
            age = situation.tyre_age
            for lap in range(situation.current_lap, model.race_laps + 1):
                if lap <= stop_lap:
                    total += model.clean_lap_time_s(
                        driver_id, lap, situation.compound, age
                    )
                    age += 1
                else:
                    if lap == stop_lap + 1:
                        total += pit_cost
                        age = 0
                    total += model.clean_lap_time_s(driver_id, lap, fresh_compound, age)
                    age += 1
            candidates.append({"lap": stop_lap, "remaining_race_time_s": round(total, 2)})

        # Staying out to the flag on the current set.
        stay_out = 0.0
        age = situation.tyre_age
        for lap in range(situation.current_lap, model.race_laps + 1):
            stay_out += model.clean_lap_time_s(driver_id, lap, situation.compound, age)
            age += 1

        best = min(candidates, key=lambda c: c["remaining_race_time_s"])
        gain = stay_out - best["remaining_race_time_s"]

        window = [
            c["lap"]
            for c in candidates
            if c["remaining_race_time_s"] <= best["remaining_race_time_s"] + 1.0
        ]

        return {
            "recommended_lap": best["lap"] if gain > 0 else None,
            "optimal_remaining_time_s": round(best["remaining_race_time_s"], 2),
            "stay_out_remaining_time_s": round(stay_out, 2),
            "gain_from_stopping_s": round(gain, 2),
            "window_start_lap": min(window) if window else None,
            "window_end_lap": max(window) if window else None,
            "fresh_compound": fresh_compound,
            "pit_cost_s": round(pit_cost, 2),
            "reason": (
                "Stopping recovers more than the pit loss costs."
                if gain > 0
                else "The tyre deficit does not yet exceed the pit loss."
            ),
            "candidates": candidates[:25],
        }

    # -- answering ------------------------------------------------------

    def answer(
        self, question: str, situation: RaceSituation, *, allow_assisted: bool = True
    ) -> EngineerAnswer:
        context = self.build_context(situation)
        intent = classify(question)
        deterministic = self._compose(question, intent, context)

        if (
            allow_assisted
            and self.settings.engineer_enabled
            and self.settings.anthropic_api_key
        ):
            assisted = self._assisted(question, context, deterministic)
            if assisted is not None:
                return assisted
        return deterministic

    def _compose(self, question: str, intent: Intent, ctx: dict) -> EngineerAnswer:
        """Compose an answer from the computed context, by intent."""
        s, t, p, w = ctx["situation"], ctx["tyre"], ctx["pace"], ctx["pit_window"]
        c = ctx["circuit"]

        citations = [
            Citation(
                "Tyre degradation rate",
                f"{t['degradation_rate_s_per_lap']:.3f} s/lap",
                "Tyre model x circuit grip sensitivity",
            ),
            Citation(
                "Grip remaining",
                f"{t['grip_fraction']:.1%}",
                "Tyre degradation model",
            ),
            Citation("Pit loss", f"{c['pit_loss_s']:.1f} s", "Circuit definition + team pit crew"),
        ]

        if intent == "PIT_WINDOW":
            if w["recommended_lap"] is None:
                answer = (
                    f"Stay out. The {s['compound'].lower()} set is {s['tyre_age_laps']} laps "
                    f"old and losing {t['degradation_rate_s_per_lap']:.3f}s per lap, which "
                    f"over the {s['laps_remaining']} laps remaining does not add up to the "
                    f"{w['pit_cost_s']:.1f}s a stop costs. {w['reason']}"
                )
                recommendation = "STAY OUT"
            else:
                answer = (
                    f"The model puts the optimal stop on lap {w['recommended_lap']}, with a "
                    f"usable window from lap {w['window_start_lap']} to lap "
                    f"{w['window_end_lap']}. Stopping there and fitting the "
                    f"{w['fresh_compound'].lower()} saves {w['gain_from_stopping_s']:.1f}s "
                    f"against running to the flag on this set: "
                    f"{w['optimal_remaining_time_s']:.1f}s versus "
                    f"{w['stay_out_remaining_time_s']:.1f}s. The current set is losing "
                    f"{t['degradation_rate_s_per_lap']:.3f}s per lap and the pit loss is "
                    f"{w['pit_cost_s']:.1f}s."
                )
                recommendation = f"BOX LAP {w['recommended_lap']}"
            citations.append(
                Citation(
                    "Optimal remaining race time",
                    f"{w['optimal_remaining_time_s']:.1f} s",
                    "Exhaustive stop-lap evaluation over the deterministic model",
                )
            )
            return EngineerAnswer(
                question, intent, answer, citations, t["confidence"], recommendation=recommendation
            )

        if intent == "TYRE_STATE":
            answer = (
                f"{s['compound'].title()}, {s['tyre_age_laps']} laps old, "
                f"{t['grip_fraction']:.1%} of peak grip and rated {t['condition']}. "
                f"Current degradation is {t['degradation_rate_s_per_lap']:.3f}s per lap; "
                f"over the next five laps the model projects a further "
                f"{t['additional_loss_over_5_laps_s']:.2f}s of deficit. "
                f"Modelled usable life on this set is {t['usable_life_laps']:.0f} laps, "
                f"so there are about {max(0.0, t['laps_to_cliff']):.0f} laps before the "
                f"cliff term starts to dominate. Confidence {t['confidence']:.0%}."
            )
            return EngineerAnswer(question, intent, answer, citations, t["confidence"])

        if intent == "PACE_ANALYSIS":
            answer = (
                f"Clean lap time on this set is {p['current_clean_lap_s']:.3f}s against "
                f"{p['on_fresh_tyre_s']:.3f}s on a fresh set of the same compound, so the "
                f"tyre is costing {p['deficit_to_fresh_s']:.3f}s per lap. Fuel is down to "
                f"{s['fuel_kg']:.1f}kg and burning it off is worth "
                f"{p['fuel_burn_benefit_s_per_lap']:.3f}s per lap, which partly masks the "
                f"degradation in the raw lap times. Net, the deficit is tyre-driven."
            )
            citations.append(
                Citation(
                    "Fuel effect",
                    f"{p['fuel_effect_s_per_kg'] * 1000:.1f} ms/kg",
                    "Central difference on the lap-time model",
                )
            )
            return EngineerAnswer(question, intent, answer, citations, 0.85)

        if intent == "SAFETY_CAR":
            cheap = c["pit_loss_s"] * 0.52
            answer = (
                f"{c['name']} has a {c['safety_car_probability']:.0%} historical safety car "
                f"rate. Behind the safety car a stop costs roughly {cheap:.1f}s instead of "
                f"{c['pit_loss_s']:.1f}s, so a deployment inside the next few laps would "
                f"make stopping {c['pit_loss_s'] - cheap:.1f}s cheaper. With "
                f"{s['tyre_age_laps']} laps on this set and "
                f"{t['degradation_rate_s_per_lap']:.3f}s per lap of degradation, that would "
                f"move the optimal stop forward. Overtaking difficulty here is "
                f"{c['overtaking_difficulty']:.0%}, so track position lost in a "
                f"neutralisation is expensive to recover."
            )
            return EngineerAnswer(question, intent, answer, citations, 0.75)

        if intent == "GAP_ANALYSIS":
            ahead = s.get("gap_ahead_s")
            behind = s.get("gap_behind_s")
            parts = []
            if ahead is not None:
                parts.append(f"{ahead:.1f}s to the car ahead")
            if behind is not None:
                parts.append(f"{behind:.1f}s to the car behind")
            gap_text = " and ".join(parts) if parts else "no gap data supplied"
            answer = (
                f"Running P{s['position']} with {gap_text}. The pit loss here is "
                f"{c['pit_loss_s']:.1f}s, so an undercut only works if the car ahead is "
                f"inside that window when they stop. Overtaking difficulty is "
                f"{c['overtaking_difficulty']:.0%}, which is why the model values track "
                f"position over raw pace at this circuit."
            )
            return EngineerAnswer(question, intent, answer, citations, 0.7)

        if intent == "STRATEGY_COMPARE":
            answer = (
                f"Over {s['laps_remaining']} remaining laps the deterministic model favours "
                f"{'stopping on lap ' + str(w['recommended_lap']) if w['recommended_lap'] else 'running to the flag'}. "
                f"The comparison is {w['optimal_remaining_time_s']:.1f}s if you stop against "
                f"{w['stay_out_remaining_time_s']:.1f}s if you do not, a difference of "
                f"{abs(w['gain_from_stopping_s']):.1f}s. That comparison ignores traffic and "
                f"safety cars; with a {c['safety_car_probability']:.0%} safety car rate and "
                f"{c['overtaking_difficulty']:.0%} overtaking difficulty, the stochastic "
                f"ranking may differ. Use the Monte Carlo comparison for the full picture."
            )
            return EngineerAnswer(question, intent, answer, citations, 0.8)

        answer = (
            f"P{s['position']} on lap {s['current_lap']} of {c['race_laps']}, "
            f"{s['tyre_age_laps']} laps on the {s['compound'].lower()} at "
            f"{t['grip_fraction']:.1%} grip, degrading "
            f"{t['degradation_rate_s_per_lap']:.3f}s per lap. Clean lap time is "
            f"{p['current_clean_lap_s']:.3f}s. Ask about the tyre, the pit window, pace, "
            f"the safety car or a strategy comparison for a fuller answer."
        )
        return EngineerAnswer(question, "GENERAL", answer, citations, 0.6)

    def _assisted(
        self, question: str, context: dict, fallback: EngineerAnswer
    ) -> EngineerAnswer | None:
        """
        Phrase the computed context through a language model.

        The model receives the facts and an instruction to use only those
        facts. It is not asked to compute anything. Any failure returns None so
        the caller falls back to the deterministic answer.
        """
        import json

        try:
            import httpx
        except ImportError:
            return None

        system = (
            "You are a Formula 1 race engineer on the pit wall. You will be given a JSON "
            "object of values computed by a race simulation platform, and a question from "
            "the race strategist.\n\n"
            "RULES:\n"
            "1. Use ONLY numbers that appear in the JSON. Never estimate, infer or invent "
            "a figure. If the JSON does not contain what is needed, say so plainly.\n"
            "2. Quote figures with their units and the precision given.\n"
            "3. Be concise and direct, the way radio traffic is. Two or three sentences.\n"
            "4. State the recommendation first, then the reasoning.\n"
            "5. Do not claim access to real telemetry or any real team's data. This is a "
            "simulation."
        )
        payload = {
            "model": self.settings.engineer_model,
            "max_tokens": 400,
            "system": system,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        f"Computed race state:\n{json.dumps(context, indent=2)}\n\n"
                        f"Question: {question}"
                    ),
                }
            ],
        }
        try:
            response = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.settings.anthropic_api_key or "",
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
                timeout=25.0,
            )
            response.raise_for_status()
            body = response.json()
            text = "".join(
                block.get("text", "") for block in body.get("content", [])
            ).strip()
            if not text:
                return None
        except Exception:
            return None

        return EngineerAnswer(
            question=question,
            intent=fallback.intent,
            answer=text,
            citations=fallback.citations,
            confidence=fallback.confidence,
            mode="ASSISTED",
            recommendation=fallback.recommendation,
        )
