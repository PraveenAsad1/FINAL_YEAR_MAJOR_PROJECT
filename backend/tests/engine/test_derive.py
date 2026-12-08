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


def test_derive_profile_fields_matching_age_has_no_note() -> None:
    """Declared age matching DOB-derived age produces no conflict note."""
    profile = Profile(age=21, date_of_birth=date(2005, 1, 10), as_of_date=date(2026, 1, 10))
    data, notes = derive_profile_fields(profile)
    assert data["age"] == 21
    assert notes == {}


@pytest.mark.parametrize("declared_age", [20, 25])
def test_derive_profile_fields_dob_wins_on_any_conflict(declared_age: int) -> None:
    """When declared age differs from DOB-derived age by any amount, DOB wins with note."""
    profile = Profile(
        age=declared_age,
        date_of_birth=date(2005, 1, 10),
        as_of_date=date(2026, 1, 10),
    )
    data, notes = derive_profile_fields(profile)
    assert data["age"] == 21
    assert notes["age"] == f"declared age {declared_age} conflicts with DOB-derived 21"
