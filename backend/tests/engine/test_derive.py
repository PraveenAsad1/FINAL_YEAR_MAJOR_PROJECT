"""Unit tests for pure derived profile field computation."""

from __future__ import annotations

from datetime import date

import pytest

from app.engine.derive import compute_age, derive_profile_fields
from app.models.profile import Profile


@pytest.mark.parametrize(
    ("dob", "as_of", "expected_age"),
    [
        (date(2000, 6, 15), date(2026, 6, 14), 25),
        (date(2000, 6, 15), date(2026, 6, 15), 26),
        (date(2000, 6, 15), date(2026, 6, 16), 26),
        (date(2000, 2, 29), date(2026, 2, 28), 25),
        (date(2000, 2, 29), date(2026, 3, 1), 26),
    ],
)
def test_compute_age_birthday_boundaries(dob: date, as_of: date, expected_age: int) -> None:
    """Verify whole-year age on day before, day of, and day after birthday."""
    assert compute_age(dob, as_of) == expected_age


def test_derive_profile_fields_populates_missing_age() -> None:
    """Missing age is derived when date_of_birth and as_of_date are present."""
    profile = Profile(date_of_birth=date(2005, 1, 10), as_of_date=date(2026, 1, 10))
    data, notes = derive_profile_fields(profile)
    assert data["age"] == 21
    assert notes == {}


def test_derive_profile_fields_allows_one_year_tolerance() -> None:
    """Declared age within 1 year of DOB-derived age is not flagged contradictory."""
    profile = Profile(age=20, date_of_birth=date(2005, 1, 10), as_of_date=date(2026, 1, 10))
    data, notes = derive_profile_fields(profile)
    assert data["age"] == 20
    assert notes == {}


def test_derive_profile_fields_flags_contradiction_over_one_year() -> None:
    """Declared age differing by more than 1 year records contradictory input note."""
    profile = Profile(age=25, date_of_birth=date(2005, 1, 10), as_of_date=date(2026, 1, 10))
    _, notes = derive_profile_fields(profile)
    assert "age" in notes
    assert "contradictory input" in notes["age"].lower()
