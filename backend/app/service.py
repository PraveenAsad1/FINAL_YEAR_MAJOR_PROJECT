"""Pure eligibility evaluation service coordinating versioning and decision engine."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.engine.counterfactual import counterfactuals, missing_fields
from app.engine.evaluator import decide
from app.engine.versioning import select_rule
from app.explain.explainer import explain as explain_result
from app.models.profile import Profile
from app.models.rules import Rule


def _manual_review_result(
    scheme_id: str,
    as_of: date,
    reason: str,
    include_explanation: bool,
) -> dict[str, Any]:
    """Build a MANUAL_REVIEW evaluation result when no single rule version applies."""
    result: dict[str, Any] = {
        "scheme_id": scheme_id,
        "status": "MANUAL_REVIEW",
        "reason": reason,
        "version": None,
        "policy_version": None,
        "effective_from": None,
        "effective_to": None,
        "scheme_status": None,
        "as_of_date": as_of,
        "eligibility_trace": [],
        "exclusion_trace": [],
        "manual_review_trace": [],
        "counterfactuals": [],
        "missing_fields": [],
    }
    if include_explanation:
        result["explanation"] = explain_result(result)
    return result


def evaluate(
    rules: list[Rule],
    scheme_id: str,
    profile: Profile,
    *,
    include_explanation: bool = False,
) -> dict[str, Any]:
    """Evaluate a profile against the active rule version for scheme_id."""
    as_of = profile.as_of_date or date.today()
    try:
        rule = select_rule(rules, scheme_id, as_of)
    except ValueError as exc:
        return _manual_review_result(
            scheme_id, as_of, f"policy conflict: {exc}", include_explanation
        )

    if rule is None:
        return _manual_review_result(
            scheme_id,
            as_of,
            f"no policy version in force on {as_of.isoformat()}",
            include_explanation,
        )

    eval_profile = (
        profile
        if profile.as_of_date is not None
        else profile.model_copy(update={"as_of_date": as_of})
    )
    result = decide(rule, eval_profile)
    result.update(
        {
            "policy_version": rule.policy_version,
            "effective_from": rule.effective_from,
            "effective_to": rule.effective_to,
            "scheme_status": rule.status,
            "as_of_date": as_of,
            "reason": None,
            "counterfactuals": counterfactuals(rule, eval_profile),
            "missing_fields": missing_fields(rule, eval_profile),
        }
    )
    if include_explanation:
        result["explanation"] = explain_result(result)
    return result


def evaluate_all(
    rules: list[Rule],
    profile: Profile,
    *,
    include_explanation: bool = False,
) -> list[dict[str, Any]]:
    """Evaluate a profile across every distinct scheme_id present in rules."""
    scheme_ids = list(dict.fromkeys(rule.scheme_id for rule in rules))
    return [
        evaluate(rules, scheme_id, profile, include_explanation=include_explanation)
        for scheme_id in scheme_ids
    ]
