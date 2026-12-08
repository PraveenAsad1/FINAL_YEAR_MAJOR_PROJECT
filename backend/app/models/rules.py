"""Pydantic v2 models for policy rules, conditions, and source anchors."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

Operator = Literal[">=", "<=", ">", "<", "==", "!=", "in", "not_in"]
LogicOp = Literal["AND", "OR", "NOT"]
RuleStatus = Literal["active", "discontinued", "renamed"]


class Source(BaseModel):
    """Source anchor linking a rule condition to a policy document clause."""

    document_id: str
    page: int
    clause: str
    quote: str


class Leaf(BaseModel):
    """Atomic predicate comparing a profile field against a required value."""

    field: str
    operator: Operator
    value: Any
    source: Source | None = None


class Group(BaseModel):
    """Boolean group combining leaf predicates or nested groups."""

    logic: LogicOp
    conditions: list[Leaf | Group]

    @model_validator(mode="after")
    def validate_condition_arity(self) -> Group:
        """Enforce arity constraints: NOT takes 1 condition, AND/OR take at least 1."""
        if self.logic == "NOT" and len(self.conditions) != 1:
            raise ValueError("NOT group must have exactly 1 condition.")
        if self.logic in ("AND", "OR") and len(self.conditions) < 1:
            raise ValueError(f"{self.logic} group must have at least 1 condition.")
        return self


Group.model_rebuild()


class Rule(BaseModel):
    """Versioned government scheme eligibility and exclusion rule."""

    scheme_id: str
    scheme_name: str
    policy_version: str
    effective_from: date
    effective_to: date | None = None
    jurisdiction: str
    status: RuleStatus
    requires_manual_review: bool = False
    manual_review_if: list[Leaf | Group] = Field(default_factory=list)
    eligibility: Group
    exclusions: list[Leaf | Group] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_effective_dates(self) -> Rule:
        """Ensure effective_to is on or after effective_from when set."""
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be greater than or equal to effective_from.")
        return self


Rule.model_rebuild()
