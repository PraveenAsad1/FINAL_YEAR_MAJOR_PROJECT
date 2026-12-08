"""Pydantic v2 model for self-declared applicant profile data."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel


class Profile(BaseModel):
    """All-optional typed applicant profile used for eligibility verification."""

    age: int | None = None
    date_of_birth: date | None = None
    state: str | None = None
    annual_family_income: int | float | None = None
    education_level: str | None = None
    occupation: str | None = None
    category: str | None = None
    residence_type: str | None = None
    land_holding_hectares: int | float | None = None
    gender: str | None = None
    has_other_scholarship: bool | None = None
    as_of_date: date | None = None

    def to_flat_dict(self) -> dict[str, Any]:
        """Convert the profile to a flat dictionary, dropping None values."""
        return self.model_dump(exclude_none=True)
