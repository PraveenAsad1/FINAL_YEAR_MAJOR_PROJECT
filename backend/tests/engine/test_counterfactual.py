"""Tests for deterministic eligibility counterfactuals."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.config import RULES_DIR
from app.engine.counterfactual import counterfactuals, missing_fields
from app.engine.evaluator import decide
from app.models.profile import Profile
from app.models.rules import Group, Leaf, Rule
from app.rules_io import load_rule_file


def _rule(eligibility: Group, *, manual_review_if: list[Leaf] | None = None) -> Rule:
    return Rule(
        scheme_id="TEST",
        scheme_name="Test Scheme",
        policy_version="1",
        effective_from=date(2020, 1, 1),
        jurisdiction="Central",
        status="active",
        eligibility=eligibility,
        manual_review_if=manual_review_if or [],
    )


def _and(*conditions: Leaf) -> Group:
    return Group(logic="AND", conditions=list(conditions))


def test_income_boundary_counterfactual_does_not_mutate_profile() -> None:
    rule = _rule(
        _and(Leaf(field="annual_family_income", operator="<=", value=250_000))
    )
    profile = Profile(annual_family_income=250_001)
    original = profile.model_dump()

    results = counterfactuals(rule, profile)

    assert results == [
        {
            "changes": [
                {"field": "annual_family_income", "from": 250_001, "to": 250_000}
            ],
            "resulting_status": "ELIGIBLE",
            "actionable": True,
            "note": (
                "Counterfactual describes blocking facts only; "
                "not advice to alter declared data."
            ),
        }
    ]
    assert profile.model_dump() == original


def test_unknown_leaf_is_reported_as_missing() -> None:
    rule = _rule(_and(Leaf(field="education_level", operator="==", value="graduate")))
    profile = Profile()

    assert decide(rule, profile)["status"] == "INSUFFICIENT_INFORMATION"
    assert missing_fields(rule, profile) == ["education_level"]
    assert counterfactuals(rule, profile)[0]["changes"] == [
        {"field": "education_level", "from": None, "to": "graduate"}
    ]


def test_pm_kisan_marks_immutable_fact_non_actionable() -> None:
    rule = load_rule_file(RULES_DIR / "gold" / "pm_kisan.json")
    profile_data: dict[str, Any] = {
        "state": "Andhra Pradesh",
        "family_owns_cultivable_land": True,
        "name_in_land_records": True,
        "owned_land_on_2019_02_01": False,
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

    results = counterfactuals(rule, Profile(**profile_data))
    immutable_result = next(
        result
        for result in results
        if result["changes"][0]["field"] == "owned_land_on_2019_02_01"
    )
    assert immutable_result["actionable"] is False


def test_two_field_combination_is_found_when_singles_fail() -> None:
    rule = _rule(
        _and(
            Leaf(field="age", operator=">=", value=18),
            Leaf(field="annual_family_income", operator="<=", value=250_000),
        )
    )
    results = counterfactuals(rule, Profile(age=17, annual_family_income=250_001))

    assert results == [
        {
            "changes": [
                {"field": "age", "from": 17, "to": 18},
                {"field": "annual_family_income", "from": 250_001, "to": 250_000},
            ],
            "resulting_status": "ELIGIBLE",
            "actionable": False,
            "note": "Includes immutable fact(s); counterfactual describes blocking facts only.",
        }
    ]


def test_empty_for_eligible_or_manual_review_and_order_is_deterministic() -> None:
    either_rule = _rule(
        Group(
            logic="OR",
            conditions=[
                Leaf(field="age", operator=">=", value=18),
                Leaf(field="annual_family_income", operator="<=", value=250_000),
            ],
        )
    )
    profile = Profile(age=17, annual_family_income=250_001)
    expected_fields = ["age", "annual_family_income"]
    assert [item["changes"][0]["field"] for item in counterfactuals(either_rule, profile)] == (
        expected_fields
    )
    assert counterfactuals(either_rule, profile) == counterfactuals(either_rule, profile)
    assert counterfactuals(either_rule, Profile(age=18)) == []

    pm_kisan = load_rule_file(RULES_DIR / "gold" / "pm_kisan.json")
    review_profile = Profile(
        state="Jharkhand",
        family_owns_cultivable_land=True,
        name_in_land_records=False,
        owned_land_on_2019_02_01=True,
        is_institutional_landholder=False,
        family_has_constitutional_post_holder=False,
        family_has_minister_legislator_mayor_or_district_panchayat_chair=False,
        family_has_govt_employee_or_retiree_non_mts=False,
        family_has_pensioner_monthly_pension_gte_10000_non_mts=False,
        family_has_income_tax_payer_last_assessment_year=False,
        family_has_registered_practising_professional=False,
        is_new_beneficiary=False,
        is_nri_under_income_tax_act=False,
    )
    assert decide(pm_kisan, review_profile)["status"] == "MANUAL_REVIEW"
    assert counterfactuals(pm_kisan, review_profile) == []


def test_counterfactual_does_not_suggest_suppressing_manual_review() -> None:
    rule = _rule(
        _and(Leaf(field="annual_family_income", operator="<=", value=250_000)),
        manual_review_if=[Leaf(field="gender", operator="==", value="female")],
    )

    assert decide(rule, Profile(annual_family_income=250_001, gender="female"))["status"] == (
        "INELIGIBLE"
    )
    assert counterfactuals(rule, Profile(annual_family_income=250_001, gender="female")) == []
