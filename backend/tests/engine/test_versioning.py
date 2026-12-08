"""Unit tests for rule version selection and effective date validation."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from app.engine.versioning import select_rule
from app.models.rules import Group, Leaf, Rule, RuleStatus


def _versioned_rule(
    *,
    scheme_id: str = "PM-KISAN",
    version: str,
    effective_from: date,
    effective_to: date | None = None,
    status: RuleStatus = "active",
) -> Rule:
    """Create a minimal Rule with given effective window and status."""
    return Rule(
        scheme_id=scheme_id,
        scheme_name="Test Scheme",
        policy_version=version,
        effective_from=effective_from,
        effective_to=effective_to,
        jurisdiction="Central",
        status=status,
        eligibility=Group(
            logic="AND",
            conditions=[Leaf(field="age", operator=">=", value=18)],
        ),
    )


def test_rule_rejects_effective_to_before_effective_from() -> None:
    """Rule validation fails when effective_to precedes effective_from."""
    with pytest.raises(ValidationError):
        _versioned_rule(
            version="v1",
            effective_from=date(2025, 6, 1),
            effective_to=date(2025, 5, 31),
        )


@pytest.mark.parametrize(
    ("as_of", "expected_version"),
    [
        (date(2023, 12, 31), None),  # before start
        (date(2024, 1, 1), "v1"),    # on start date
        (date(2024, 6, 15), "v1"),   # inside v1
        (date(2024, 12, 31), "v1"),  # on inclusive end date
        (date(2025, 1, 15), None),   # gap between versions
        (date(2025, 2, 1), "v2"),    # on open-ended v2 start
        (date(2030, 1, 1), "v2"),    # open-ended future date
    ],
)
def test_select_rule_boundaries_and_gaps(as_of: date, expected_version: str | None) -> None:
    """Select correct version across start, end, gap, and open-ended dates."""
    rules = [
        _versioned_rule(
            version="v1",
            effective_from=date(2024, 1, 1),
            effective_to=date(2024, 12, 31),
        ),
        _versioned_rule(
            version="v2",
            effective_from=date(2025, 2, 1),
            effective_to=None,
        ),
        _versioned_rule(
            scheme_id="OTHER-SCHEME",
            version="other-v1",
            effective_from=date(2020, 1, 1),
            effective_to=None,
        ),
    ]
    selected = select_rule(rules, "PM-KISAN", as_of)
    if expected_version is None:
        assert selected is None
    else:
        assert selected is not None
        assert selected.policy_version == expected_version


def test_select_rule_raises_on_overlap() -> None:
    """Overlapping versions for the same scheme on as_of raise ValueError."""
    rules = [
        _versioned_rule(
            version="v1",
            effective_from=date(2024, 1, 1),
            effective_to=date(2024, 12, 31),
        ),
        _versioned_rule(
            version="v2",
            effective_from=date(2024, 12, 31),
            effective_to=None,
        ),
    ]
    with pytest.raises(ValueError, match="PM-KISAN"):
        select_rule(rules, "PM-KISAN", date(2024, 12, 31))


@pytest.mark.parametrize("status", ["discontinued", "renamed"])
def test_select_rule_returns_discontinued_or_renamed(status: RuleStatus) -> None:
    """Discontinued and renamed rules are still returned by select_rule."""
    rule = _versioned_rule(
        version="v1",
        effective_from=date(2024, 1, 1),
        effective_to=None,
        status=status,
    )
    selected = select_rule([rule], "PM-KISAN", date(2025, 1, 1))
    assert selected is not None
    assert selected.status == status
