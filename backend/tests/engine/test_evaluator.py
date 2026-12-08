"""Unit and boundary tests for the deterministic tri-state rule evaluator."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from app.engine.evaluator import T, decide
from app.models.profile import Profile
from app.models.rules import Group, Leaf, Rule, Source


def _make_rule(
    eligibility: Group,
    exclusions: list[Leaf | Group] | None = None,
    requires_manual_review: bool = False,
) -> Rule:
    """Create a minimal valid Rule fixture for evaluator tests."""
    return Rule(
        scheme_id="TEST-SCHEME-01",
        scheme_name="Test Welfare Scheme",
        policy_version="2026.1",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        jurisdiction="Central",
        status="active",
        requires_manual_review=requires_manual_review,
        eligibility=eligibility,
        exclusions=exclusions or [],
    )


@pytest.mark.parametrize(
    ("income", "expected_status"),
    [
        (200_000, "ELIGIBLE"),
        (199_999, "ELIGIBLE"),
        (200_001, "INELIGIBLE"),
    ],
)
def test_income_boundary_at_limit(income: int, expected_status: str) -> None:
    """Check <= boundary at limit, limit - 1, and limit + 1."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="annual_family_income", operator="<=", value=200_000)],
        )
    )
    result = decide(rule, Profile(annual_family_income=income))
    assert result["scheme_id"] == "TEST-SCHEME-01"
    assert result["version"] == "2026.1"
    assert result["status"] == expected_status


def test_missing_field_yields_insufficient_information() -> None:
    """Missing profile field evaluates to UNKNOWN and INSUFFICIENT_INFORMATION."""
    source = Source(
        document_id="doc-01",
        page=2,
        clause="3.1",
        quote="Applicant age must be at least 18 years.",
    )
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="age", operator=">=", value=18, source=source)],
        )
    )
    result = decide(rule, Profile())
    assert result["status"] == "INSUFFICIENT_INFORMATION"
    assert len(result["eligibility_trace"]) == 1
    entry = result["eligibility_trace"][0]
    assert entry["field"] == "age"
    assert entry["operator"] == ">="
    assert entry["required"] == 18
    assert entry["actual"] is None
    assert entry["result"] == T.UNKNOWN
    assert entry["source"] == source.model_dump()


def test_fail_beats_unknown() -> None:
    """FAIL dominates UNKNOWN: age 17 with missing income must be INELIGIBLE."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[
                Leaf(field="age", operator=">=", value=18),
                Leaf(field="annual_family_income", operator="<=", value=250_000),
            ],
        )
    )
    result = decide(rule, Profile(age=17))
    assert result["status"] == "INELIGIBLE"
    results_by_field = {e["field"]: e["result"] for e in result["eligibility_trace"]}
    assert results_by_field["age"] == T.FAIL
    assert results_by_field["annual_family_income"] == T.UNKNOWN


@pytest.mark.parametrize(
    ("has_other_scholarship", "expected_status"),
    [
        (True, "INELIGIBLE"),
        (False, "ELIGIBLE"),
        (None, "INSUFFICIENT_INFORMATION"),
    ],
)
def test_exclusions_pass_fail_unknown(
    has_other_scholarship: bool | None,
    expected_status: str,
) -> None:
    """Exclusion PASS -> INELIGIBLE, FAIL -> ELIGIBLE, UNKNOWN -> INSUFFICIENT_INFORMATION."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="age", operator=">=", value=18)],
        ),
        exclusions=[Leaf(field="has_other_scholarship", operator="==", value=True)],
    )
    result = decide(rule, Profile(age=20, has_other_scholarship=has_other_scholarship))
    assert result["status"] == expected_status


@pytest.mark.parametrize(
    ("profile_kwargs", "expected_status"),
    [
        ({"age": 22, "state": "AP", "residence_type": "urban"}, "ELIGIBLE"),
        ({"age": 22, "state": "TG", "residence_type": "rural"}, "ELIGIBLE"),
        ({"age": 22, "state": "MH", "residence_type": "urban"}, "INELIGIBLE"),
        ({"age": 22, "state": "AP", "residence_type": "rural"}, "INELIGIBLE"),
        ({"age": 17, "state": "AP", "residence_type": "urban"}, "INELIGIBLE"),
        ({"age": 22, "state": "AP"}, "INSUFFICIENT_INFORMATION"),
    ],
)
def test_nested_and_or_not(profile_kwargs: dict[str, Any], expected_status: str) -> None:
    """Verify nested AND / OR / NOT tri-state evaluation."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[
                Leaf(field="age", operator=">=", value=18),
                Group(
                    logic="OR",
                    conditions=[
                        Group(
                            logic="AND",
                            conditions=[
                                Leaf(field="state", operator="==", value="AP"),
                                Group(
                                    logic="NOT",
                                    conditions=[
                                        Leaf(field="residence_type", operator="==", value="rural")
                                    ],
                                ),
                            ],
                        ),
                        Leaf(field="state", operator="==", value="TG"),
                    ],
                ),
            ],
        )
    )
    result = decide(rule, Profile(**profile_kwargs))
    assert result["status"] == expected_status


@pytest.mark.parametrize(
    ("age", "expected_status"),
    [
        (17, "INELIGIBLE"),
        (25, "MANUAL_REVIEW"),
        (None, "MANUAL_REVIEW"),
    ],
)
def test_requires_manual_review_priority(age: int | None, expected_status: str) -> None:
    """Confirmed FAIL yields INELIGIBLE; otherwise requires_manual_review yields MANUAL_REVIEW."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="age", operator=">=", value=18)],
        ),
        requires_manual_review=True,
    )
    result = decide(rule, Profile(age=age))
    assert result["status"] == expected_status


@pytest.mark.parametrize(
    ("operator", "bad_value"),
    [
        (">=", "eighteen"),
        ("==", "18"),
        ("in", "18"),
        ("in", ["18", "19"]),
    ],
)
def test_type_mismatch_does_not_raise(operator: str, bad_value: Any) -> None:
    """Type mismatches never crash; they yield UNKNOWN with an error note."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="age", operator=operator, value=bad_value)],  # type: ignore[arg-type]
        )
    )
    result = decide(rule, Profile(age=18))
    assert result["status"] == "INSUFFICIENT_INFORMATION"
    entry = result["eligibility_trace"][0]
    assert entry["result"] == T.UNKNOWN
    assert entry["note"] is not None
    assert "mismatch" in entry["note"].lower()


@pytest.mark.parametrize(
    ("operator", "category", "expected_status"),
    [
        ("in", "SC", "ELIGIBLE"),
        ("in", "GEN", "INELIGIBLE"),
        ("in", None, "INSUFFICIENT_INFORMATION"),
        ("not_in", "GEN", "ELIGIBLE"),
        ("not_in", "SC", "INELIGIBLE"),
        ("not_in", None, "INSUFFICIENT_INFORMATION"),
    ],
)
def test_in_and_not_in_operators(
    operator: str,
    category: str | None,
    expected_status: str,
) -> None:
    """Verify in and not_in operators including missing profile values."""
    rule = _make_rule(
        eligibility=Group(
            logic="AND",
            conditions=[
                Leaf(field="category", operator=operator, value=["SC", "ST"])  # type: ignore[arg-type]
            ],
        )
    )
    result = decide(rule, Profile(category=category))
    assert result["status"] == expected_status


def test_group_arity_validation() -> None:
    """NOT requires 1 condition; AND/OR require at least 1 condition."""
    leaf = Leaf(field="age", operator=">=", value=18)

    with pytest.raises(ValidationError):
        Group(logic="NOT", conditions=[])

    with pytest.raises(ValidationError):
        Group(logic="NOT", conditions=[leaf, leaf])

    with pytest.raises(ValidationError):
        Group(logic="AND", conditions=[])

    with pytest.raises(ValidationError):
        Group(logic="OR", conditions=[])


def test_profile_to_flat_dict_drops_none() -> None:
    """Profile.to_flat_dict omits unset None fields and retains provided ones."""
    profile = Profile(age=21, state="AP", has_other_scholarship=False)
    assert profile.to_flat_dict() == {
        "age": 21,
        "state": "AP",
        "has_other_scholarship": False,
    }
