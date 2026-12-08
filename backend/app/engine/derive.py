"""Pure functions for deriving and validating profile fields."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.models.profile import Profile


def compute_age(date_of_birth: date, as_of_date: date) -> int:
    """Compute whole-year age on as_of_date from date_of_birth."""
    years = as_of_date.year - date_of_birth.year
    if (as_of_date.month, as_of_date.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years


def derive_profile_fields(profile: Profile) -> tuple[dict[str, Any], dict[str, str]]:
    """Return flat profile fields with derived values and any contradiction notes."""
    data = profile.to_flat_dict()
    field_notes: dict[str, str] = {}

    if profile.date_of_birth is not None and profile.as_of_date is not None:
        derived_age = compute_age(profile.date_of_birth, profile.as_of_date)
        if derived_age < 0:
            field_notes["age"] = (
                f"contradictory input: date_of_birth ({profile.date_of_birth.isoformat()}) "
                f"is after as_of_date ({profile.as_of_date.isoformat()})."
            )
        elif profile.age is None:
            data["age"] = derived_age
        elif abs(profile.age - derived_age) > 1:
            field_notes["age"] = (
                f"contradictory input: declared age ({profile.age}) conflicts with "
                f"derived age ({derived_age})."
            )

    return data, field_notes
