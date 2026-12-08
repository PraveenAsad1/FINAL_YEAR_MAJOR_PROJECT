"""Gold rule evaluation tests for PM-KISAN."""

from __future__ import annotations

from datetime import date

import pytest

from app.config import RULES_DIR
from app.engine.evaluator import decide
from app.models.profile import Profile
from app.rules_io import load_rule_file


def _clean_farmer_kwargs() -> dict[str, object]:
    """Return a clean eligible PM-KISAN farmer profile kwargs dict."""
    return {
        "state": "Andhra Pradesh",
        "as_of_date": date(2026, 1, 1),
        "family_owns_cultivable_land": True,
        "name_in_land_records": True,
        "owned_land_on_2019_02_01": True,
        "land_acquired_by_succession": False,
        "is_institutional_landholder": False,
        "family_has_constitutional_post_holder": False,
        "family_has_minister_legislator_mayor_or_district_panchayat_chair": False,
        "family_has_govt_employee_or_retiree_non_mts": False,
        "family_has_pensioner_monthly_pension_gte_10000_non_mts": False,
        "family_has_income_tax_payer_last_assessment_year": False,
        "family_has_registered_practising_professional": False,
        "is_new_beneficiary": False,
        "is_nri_under_income_tax_act": False,
    }


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({}, "ELIGIBLE"),
        ({"family_has_income_tax_payer_last_assessment_year": True}, "INELIGIBLE"),
        ({"family_owns_cultivable_land": None}, "INSUFFICIENT_INFORMATION"),
        ({"is_institutional_landholder": True}, "INELIGIBLE"),
        ({"is_new_beneficiary": True, "is_nri_under_income_tax_act": True}, "INELIGIBLE"),
        ({"is_new_beneficiary": False, "is_nri_under_income_tax_act": True}, "ELIGIBLE"),
        ({"state": "Jharkhand", "name_in_land_records": False}, "MANUAL_REVIEW"),
        (
            {"state": "Manipur", "family_has_income_tax_payer_last_assessment_year": True},
            "INELIGIBLE",
        ),
    ],
)
def test_pm_kisan_gold_rule_profiles(
    overrides: dict[str, object],
    expected_status: str,
) -> None:
    """Evaluate PM-KISAN gold rule across representative eligibility and exclusion profiles."""
    rule = load_rule_file(RULES_DIR / "gold" / "pm_kisan.json")
    kwargs = _clean_farmer_kwargs()
    kwargs.update(overrides)
    result = decide(rule, Profile(**kwargs))  # type: ignore[arg-type]
    assert result["status"] == expected_status
