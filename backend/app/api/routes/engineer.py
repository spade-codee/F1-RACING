"""AI Race Engineer endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import Field

from ...config import get_settings
from ...data.entrants import DRIVERS, DRIVERS_BY_ID
from ...engineer.advisor import RaceEngineer, RaceSituation
from ...schemas.common import Schema
from ...schemas.simulation import ConditionsSchema
from ...simulation.race_model import Conditions, RaceModel

router = APIRouter(prefix="/engineer", tags=["engineer"])


class SituationSchema(Schema):
    driver_id: str
    current_lap: int = Field(ge=1, le=100)
    position: int = Field(default=1, ge=1, le=30)
    compound: str = "MEDIUM"
    tyre_age: int = Field(default=0, ge=0, le=80)
    gap_ahead_s: float | None = Field(default=None, ge=0.0, le=300.0)
    gap_behind_s: float | None = Field(default=None, ge=0.0, le=300.0)
    driver_ahead_id: str | None = None
    driver_behind_id: str | None = None


class AskRequest(Schema):
    circuit_id: str
    question: str = Field(min_length=3, max_length=500)
    situation: SituationSchema
    race_laps: int | None = Field(default=None, ge=3, le=100)
    conditions: ConditionsSchema = Field(default_factory=ConditionsSchema)
    allow_assisted: bool = True


class CitationSchema(Schema):
    label: str
    value: str
    source: str


class AskResponse(Schema):
    question: str
    intent: str
    answer: str
    citations: list[CitationSchema]
    confidence: float
    mode: str
    recommendation: str | None
    context: dict


class EngineerStatus(Schema):
    enabled: bool
    mode: str
    model: str | None
    note: str


@router.get("/status", response_model=EngineerStatus)
def status() -> EngineerStatus:
    """
    Report which mode the engineer is running in.

    Surfaced so the UI can be explicit about whether answers are being phrased
    by a language model or composed deterministically. In both cases the
    numbers come from the simulation.
    """
    settings = get_settings()
    assisted = bool(settings.anthropic_api_key) and settings.engineer_enabled
    return EngineerStatus(
        enabled=settings.engineer_enabled,
        mode="ASSISTED" if assisted else "DETERMINISTIC",
        model=settings.engineer_model if assisted else None,
        note=(
            "Answers are phrased by a language model from computed values. The "
            "model is never asked to calculate anything."
            if assisted
            else "No API key configured. Answers are composed deterministically "
            "from computed model outputs. Set RI_ANTHROPIC_API_KEY to enable "
            "natural-language phrasing."
        ),
    )


@router.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    """
    Ask the race engineer a question about a race situation.

    The answer's `citations` list every model output the answer rests on, and
    `context` returns the complete computed state that was available -- so the
    exact data behind the explanation can be inspected.
    """
    if request.situation.driver_id not in DRIVERS_BY_ID:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "DRIVER_NOT_FOUND",
                "message": f"No driver with id {request.situation.driver_id!r}",
                "resource": "engineer/ask",
                "hint": "Call GET /api/drivers for the available ids.",
            },
        )

    try:
        model = RaceModel(
            request.circuit_id,
            [d.id for d in DRIVERS],
            conditions=Conditions(
                track_temp_c=request.conditions.track_temp_c,
                air_temp_c=request.conditions.air_temp_c,
                rain_probability=request.conditions.rain_probability,
                is_wet=request.conditions.is_wet,
            ),
            race_laps=request.race_laps,
        )
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CIRCUIT_NOT_FOUND",
                "message": f"No circuit with id {request.circuit_id!r}",
                "resource": "engineer/ask",
                "hint": "Call GET /api/circuits for the available ids.",
            },
        )

    if request.situation.current_lap > model.race_laps:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_SITUATION",
                "message": (
                    f"Lap {request.situation.current_lap} is beyond the race "
                    f"distance of {model.race_laps} laps"
                ),
                "resource": "engineer/ask",
                "hint": f"Use a lap between 1 and {model.race_laps}.",
            },
        )

    situation = RaceSituation(
        driver_id=request.situation.driver_id,
        current_lap=request.situation.current_lap,
        position=request.situation.position,
        compound=request.situation.compound,
        tyre_age=request.situation.tyre_age,
        gap_ahead_s=request.situation.gap_ahead_s,
        gap_behind_s=request.situation.gap_behind_s,
        driver_ahead_id=request.situation.driver_ahead_id,
        driver_behind_id=request.situation.driver_behind_id,
    )

    engineer = RaceEngineer(model)
    answer = engineer.answer(
        request.question, situation, allow_assisted=request.allow_assisted
    )
    context = engineer.build_context(situation)

    return AskResponse(
        question=answer.question,
        intent=answer.intent,
        answer=answer.answer,
        citations=[CitationSchema(**c.as_dict()) for c in answer.citations],
        confidence=answer.confidence,
        mode=answer.mode,
        recommendation=answer.recommendation,
        context=context,
    )


@router.get("/suggested-questions")
def suggested_questions() -> dict:
    """Starter questions, each mapped to the intent it exercises."""
    return {
        "questions": [
            {"text": "Should we pit now?", "intent": "PIT_WINDOW"},
            {"text": "How is the tyre holding up?", "intent": "TYRE_STATE"},
            {"text": "Why are we losing pace?", "intent": "PACE_ANALYSIS"},
            {
                "text": "What happens if a safety car comes out in the next five laps?",
                "intent": "SAFETY_CAR",
            },
            {"text": "Compare stopping now against running to the flag.", "intent": "STRATEGY_COMPARE"},
            {"text": "Can we undercut the car ahead?", "intent": "GAP_ANALYSIS"},
        ]
    }
