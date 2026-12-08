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
    family_owns_cultivable_land: bool | None = None
    name_in_land_records: bool | None = None
    owned_land_on_2019_02_01: bool | None = None
    land_acquired_by_succession: bool | None = None
    is_institutional_landholder: bool | None = None
    family_has_constitutional_post_holder: bool | None = None
    family_has_minister_legislator_mayor_or_district_panchayat_chair: bool | None = None
    family_has_govt_employee_or_retiree_non_mts: bool | None = None
    family_has_pensioner_monthly_pension_gte_10000_non_mts: bool | None = None
    family_has_income_tax_payer_last_assessment_year: bool | None = None
    family_has_registered_practising_professional: bool | None = None
    is_new_beneficiary: bool | None = None
    is_nri_under_income_tax_act: bool | None = None

    def to_flat_dict(self) -> dict[str, Any]:
        """Convert the profile to a flat dictionary, dropping None values."""
        return self.model_dump(exclude_none=True)
