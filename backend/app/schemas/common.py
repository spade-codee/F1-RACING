"""Shared schema primitives."""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

Provenance = Literal["PUBLIC", "SIMULATED", "ESTIMATED", "MODEL_OUTPUT"]

T = TypeVar("T")


class Schema(BaseModel):
    """Base model: strict, immutable-by-convention, no surprise coercion."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class ProvenanceTag(Schema):
    """
    Attaches a provenance label to a value.

    Used wherever the UI needs to distinguish a published figure from a model
    output, so that no number is ever displayed without its origin available.
    """

    value: float | int | str | None = None
    provenance: Provenance
    unit: str | None = None
    note: str | None = None


class ErrorDetail(Schema):
    """Structured error body. Every failure path returns one of these."""

    code: str = Field(description="Machine-readable error code")
    message: str = Field(description="Human-readable explanation")
    resource: str | None = None
    hint: str | None = Field(
        default=None, description="What the caller can do about it"
    )


class JobProgress(Schema):
    """Progress of an asynchronous simulation job."""

    job_id: str
    status: Literal["QUEUED", "RUNNING", "COMPLETE", "FAILED", "CANCELLED"]
    progress: float = Field(ge=0.0, le=1.0)
    completed: int = 0
    total: int = 0
    message: str | None = None
    error: ErrorDetail | None = None
    started_at: float | None = None
    finished_at: float | None = None
    elapsed_s: float | None = None


class ModelAssumptions(Schema):
    """
    The assumptions behind a computed result, returned alongside it.

    Every endpoint that returns model output includes this so a user can see
    what the number depends on without reading the source.
    """

    model_name: str
    provenance: Provenance
    assumptions: list[str]
    limitations: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
