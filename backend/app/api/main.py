"""FastAPI application exposing scheme metadata and eligibility evaluation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.config import RULES_DIR
from app.models.profile import Profile
from app.models.rules import Rule, Source
from app.rules_io import load_rules
from app.service import evaluate, evaluate_all


class HealthResponse(BaseModel):
    """Health check response."""

    status: str


class SchemeSummary(BaseModel):
    """Summary of a loaded scheme and its policy versions."""

    id: str
    name: str
    status: str
    versions: list[str]


class EvaluateRequest(BaseModel):
    """Eligibility evaluation request body."""

    profile: Profile
    scheme_id: str | None = None


class TraceEntryModel(BaseModel):
    """Per-leaf evaluation trace entry."""

    field: str
    operator: str
    required: Any
    actual: Any
    result: str
    source: Source | None = None
    note: str | None = None


class CounterfactualChangeModel(BaseModel):
    """Single field change in a counterfactual explanation."""

    model_config = ConfigDict(populate_by_name=True)

    field: str
    from_value: Any = Field(default=None, alias="from")
    to: Any


class CounterfactualModel(BaseModel):
    """Minimal counterfactual scenario reaching ELIGIBLE."""

    changes: list[CounterfactualChangeModel]
    resulting_status: str
    actionable: bool
    note: str


class ExplanationCriterionModel(BaseModel):
    """One trace-aligned criterion explanation."""

    field: str
    text: str


class ExplanationModel(BaseModel):
    """Constrained explanation of an engine decision."""

    summary: str
    criteria: list[ExplanationCriterionModel]
    source: str


class EvaluateResultModel(BaseModel):
    """Evaluation output for a single scheme."""

    scheme_id: str
    status: str
    reason: str | None = None
    version: str | None = None
    policy_version: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    scheme_status: str | None = None
    as_of_date: date
    eligibility_trace: list[TraceEntryModel] = Field(default_factory=list)
    exclusion_trace: list[TraceEntryModel] = Field(default_factory=list)
    manual_review_trace: list[TraceEntryModel] = Field(default_factory=list)
    counterfactuals: list[CounterfactualModel] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    explanation: ExplanationModel | None = None


class EvaluateResponse(BaseModel):
    """Response containing one or more scheme evaluation results."""

    results: list[EvaluateResultModel]


def _load_startup_rules(rules_dir: Path) -> list[Rule]:
    """Load published rules with source anchors, returning [] if directory is missing."""
    if not rules_dir.is_dir():
        return []
    return load_rules(rules_dir, require_sources=True)


def create_app(rules_dir: Path | None = None) -> FastAPI:
    """Build the FastAPI app, loading published rules once on startup."""
    target_dir = rules_dir if rules_dir is not None else RULES_DIR / "published"

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.rules = _load_startup_rules(target_dir)
        yield

    application = FastAPI(
        title="Policy-Aware RAG Eligibility API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.rules = []

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "Invalid value")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload.", "errors": errors},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request,
        _exc: Exception,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @application.get("/schemes", response_model=list[SchemeSummary])
    def list_schemes(request: Request) -> list[SchemeSummary]:
        rules: list[Rule] = getattr(request.app.state, "rules", [])
        grouped: dict[str, list[Rule]] = {}
        for rule in rules:
            grouped.setdefault(rule.scheme_id, []).append(rule)

        summaries: list[SchemeSummary] = []
        for scheme_id, scheme_rules in grouped.items():
            ordered = sorted(scheme_rules, key=lambda r: r.effective_from)
            latest = ordered[-1]
            summaries.append(
                SchemeSummary(
                    id=scheme_id,
                    name=latest.scheme_name,
                    status=latest.status,
                    versions=[r.policy_version for r in ordered],
                )
            )
        return summaries

    @application.post(
        "/evaluate",
        response_model=EvaluateResponse,
        response_model_exclude_unset=True,
    )
    def post_evaluate(
        body: EvaluateRequest,
        request: Request,
        explain: bool = False,
    ) -> EvaluateResponse:
        rules: list[Rule] = getattr(request.app.state, "rules", [])
        if body.scheme_id is not None:
            raw_results = [
                evaluate(
                    rules,
                    body.scheme_id,
                    body.profile,
                    include_explanation=explain,
                )
            ]
        else:
            raw_results = evaluate_all(
                rules,
                body.profile,
                include_explanation=explain,
            )
        return EvaluateResponse(
            results=[EvaluateResultModel.model_validate(item) for item in raw_results]
        )

    return application


app = create_app()
