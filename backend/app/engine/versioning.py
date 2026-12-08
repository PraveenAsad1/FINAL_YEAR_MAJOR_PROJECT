"""Pure rule version selection by scheme_id and as-of date."""

from __future__ import annotations

from datetime import date

from app.models.rules import Rule


def select_rule(rules: list[Rule], scheme_id: str, as_of: date) -> Rule | None:
    """Select the single rule version active for scheme_id on as_of date.

    effective_to is inclusive; None means open-ended. Raises ValueError if multiple
    versions overlap on as_of. Returns None if no version matches.
    """
    matching = [
        rule
        for rule in rules
        if rule.scheme_id == scheme_id
        and rule.effective_from <= as_of
        and (rule.effective_to is None or as_of <= rule.effective_to)
    ]

    if len(matching) > 1:
        versions = ", ".join(r.policy_version for r in matching)
        raise ValueError(
            f"Policy conflict for scheme '{scheme_id}' on {as_of.isoformat()}: "
            f"overlapping versions ({versions}); needs manual review."
        )

    if not matching:
        return None

    return matching[0]
