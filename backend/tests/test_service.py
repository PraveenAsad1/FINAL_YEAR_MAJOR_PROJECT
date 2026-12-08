"""Unit tests for the pure eligibility evaluation service."""

from __future__ import annotations

from datetime import date

from app.models.profile import Profile
from app.models.rules import Group, Leaf, Rule, RuleStatus
from app.service import evaluate, evaluate_all


def _make_rule(
    *,
    scheme_id: str = "PM-KISAN",
    scheme_name: str = "PM-KISAN",
    policy_version: str = "2026.1",
    effective_from: date = date(2024, 1, 1),
    effective_to: date | None = None,
    status: RuleStatus = "active",
    min_age: int = 18,
) -> Rule:
    return Rule(
        scheme_id=scheme_id,
        scheme_name=scheme_name,
        policy_version=policy_version,
        effective_from=effective_from,
        effective_to=effective_to,
        jurisdiction="Central",
        status=status,
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="age", operator=">=", value=min_age)],
        ),
    )


def test_evaluate_no_version_in_force() -> None:
    """Missing rule version for as_of date returns MANUAL_REVIEW with reason."""
    rules = [_make_rule(effective_from=date(2025, 1, 1))]
    result = evaluate(rules, "PM-KISAN", Profile(age=25, as_of_date=date(2024, 6, 1)))
    assert result["status"] == "MANUAL_REVIEW"
    assert result["reason"] == "no policy version in force on 2024-06-01"
    assert result["as_of_date"] == date(2024, 6, 1)


def test_evaluate_overlap_returns_manual_review() -> None:
    """Overlapping versions return MANUAL_REVIEW with policy conflict reason."""
    rules = [
        _make_rule(policy_version="v1", effective_from=date(2024, 1, 1)),
        _make_rule(policy_version="v2", effective_from=date(2024, 6, 1)),
    ]
    result = evaluate(rules, "PM-KISAN", Profile(age=25, as_of_date=date(2024, 7, 1)))
    assert result["status"] == "MANUAL_REVIEW"
    assert result["reason"].startswith("policy conflict:")


def test_evaluate_discontinued_scheme_includes_metadata() -> None:
    """Discontinued scheme still runs engine and attaches version/status metadata."""
    rule = _make_rule(
        policy_version="2023.1",
        effective_from=date(2023, 1, 1),
        effective_to=date(2025, 12, 31),
        status="discontinued",
    )
    result = evaluate([rule], "PM-KISAN", Profile(age=25, as_of_date=date(2024, 5, 1)))
    assert result["status"] == "ELIGIBLE"
    assert result["policy_version"] == "2023.1"
    assert result["effective_from"] == date(2023, 1, 1)
    assert result["effective_to"] == date(2025, 12, 31)
    assert result["scheme_status"] == "discontinued"
    assert result["as_of_date"] == date(2024, 5, 1)
    assert result["reason"] is None


def test_evaluate_defaults_as_of_date_to_today() -> None:
    """When profile.as_of_date is None, evaluate uses date.today()."""
    today = date.today()
    rule = _make_rule(effective_from=date(2020, 1, 1))
    result = evaluate([rule], "PM-KISAN", Profile(age=25))
    assert result["status"] == "ELIGIBLE"
    assert result["as_of_date"] == today


def test_evaluate_all_across_two_schemes() -> None:
    """evaluate_all returns one result per distinct scheme_id."""
    rules = [
        _make_rule(
            scheme_id="SCHEME-A",
            policy_version="v1",
            effective_from=date(2024, 1, 1),
            effective_to=date(2024, 12, 31),
            min_age=18,
        ),
        _make_rule(
            scheme_id="SCHEME-A",
            policy_version="v2",
            effective_from=date(2025, 1, 1),
            min_age=21,
        ),
        _make_rule(
            scheme_id="SCHEME-B",
            policy_version="v1",
            effective_from=date(2024, 1, 1),
            min_age=30,
        ),
    ]
    results = evaluate_all(rules, Profile(age=25, as_of_date=date(2026, 1, 1)))
    assert [r["scheme_id"] for r in results] == ["SCHEME-A", "SCHEME-B"]
    assert results[0]["status"] == "ELIGIBLE"
    assert results[0]["policy_version"] == "v2"
    assert results[1]["status"] == "INELIGIBLE"
