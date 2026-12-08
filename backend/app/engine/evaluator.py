"""Deterministic tri-state rule evaluator (pure functions, no I/O or network)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from app.engine.derive import derive_profile_fields
from app.models.profile import Profile
from app.models.rules import Group, Leaf, Rule


class T(StrEnum):
    """Tri-state evaluation result for conditions and boolean groups."""

    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


def _is_number(value: Any) -> bool:
    """Return True for int/float values while excluding bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_compatible_scalar(actual: Any, required: Any) -> bool:
    """Check whether two scalar values can be safely compared without type confusion."""
    if _is_number(actual) and _is_number(required):
        return True
    if isinstance(actual, bool) or isinstance(required, bool):
        return isinstance(actual, bool) and isinstance(required, bool)
    return type(actual) is type(required)


def _trace_entry(
    leaf: Leaf,
    actual: Any,
    result: T,
    note: str | None = None,
) -> dict[str, Any]:
    """Build a standardized per-leaf trace dictionary."""
    return {
        "field": leaf.field,
        "operator": leaf.operator,
        "required": leaf.value,
        "actual": actual,
        "result": result,
        "source": leaf.source.model_dump() if leaf.source is not None else None,
        "note": note,
    }


def _evaluate_membership(leaf: Leaf, actual: Any) -> tuple[T, dict[str, Any]]:
    """Evaluate 'in' and 'not_in' operators with collection and element type guards."""
    required = leaf.value
    if not isinstance(required, (list, tuple, set, frozenset)):
        note = (
            f"Type mismatch error: operator '{leaf.operator}' requires a collection, "
            f"got {type(required).__name__}."
        )
        return T.UNKNOWN, _trace_entry(leaf, actual, T.UNKNOWN, note=note)

    if any(not _is_compatible_scalar(actual, item) for item in required):
        note = (
            f"Type mismatch error: cannot apply '{leaf.operator}' between "
            f"{type(actual).__name__} and collection {required!r}."
        )
        return T.UNKNOWN, _trace_entry(leaf, actual, T.UNKNOWN, note=note)

    is_member = actual in required
    passed = is_member if leaf.operator == "in" else not is_member
    result = T.PASS if passed else T.FAIL
    return result, _trace_entry(leaf, actual, result)


def _evaluate_comparison(leaf: Leaf, actual: Any) -> tuple[T, dict[str, Any]]:
    """Evaluate scalar comparison operators with type mismatch protection."""
    required = leaf.value
    if leaf.operator in (">=", "<=", ">", "<") and (
        isinstance(actual, bool) or isinstance(required, bool)
    ):
        note = f"Type mismatch error: numeric operator '{leaf.operator}' cannot compare bool."
        return T.UNKNOWN, _trace_entry(leaf, actual, T.UNKNOWN, note=note)

    if not _is_compatible_scalar(actual, required):
        note = (
            f"Type mismatch error: cannot apply '{leaf.operator}' between "
            f"{type(actual).__name__} and {type(required).__name__}."
        )
        return T.UNKNOWN, _trace_entry(leaf, actual, T.UNKNOWN, note=note)

    try:
        if leaf.operator == "==":
            passed = bool(actual == required)
        elif leaf.operator == "!=":
            passed = bool(actual != required)
        elif leaf.operator == ">=":
            passed = bool(actual >= required)
        elif leaf.operator == "<=":
            passed = bool(actual <= required)
        elif leaf.operator == ">":
            passed = bool(actual > required)
        elif leaf.operator == "<":
            passed = bool(actual < required)
        else:
            note = f"Unsupported operator error: {leaf.operator!r}."
            return T.UNKNOWN, _trace_entry(leaf, actual, T.UNKNOWN, note=note)
    except TypeError as exc:
        note = f"Type mismatch error: {exc}"
        return T.UNKNOWN, _trace_entry(leaf, actual, T.UNKNOWN, note=note)

    result = T.PASS if passed else T.FAIL
    return result, _trace_entry(leaf, actual, result)


def _evaluate_leaf(
    leaf: Leaf,
    profile_data: dict[str, Any],
    field_notes: dict[str, str],
) -> tuple[T, dict[str, Any]]:
    """Evaluate a single Leaf predicate against flat profile values."""
    extra_note = field_notes.get(leaf.field)
    if leaf.field not in profile_data or profile_data[leaf.field] is None:
        return T.UNKNOWN, _trace_entry(leaf, None, T.UNKNOWN, note=extra_note)

    actual = profile_data[leaf.field]
    if leaf.operator in ("in", "not_in"):
        result, entry = _evaluate_membership(leaf, actual)
    else:
        result, entry = _evaluate_comparison(leaf, actual)

    if entry["note"] is None and extra_note is not None:
        entry["note"] = extra_note
    return result, entry


def _evaluate_node(
    node: Leaf | Group,
    profile_data: dict[str, Any],
    field_notes: dict[str, str],
    trace: list[dict[str, Any]],
) -> T:
    """Recursively evaluate a Leaf or Group and append per-leaf trace entries."""
    if isinstance(node, Leaf):
        result, entry = _evaluate_leaf(node, profile_data, field_notes)
        trace.append(entry)
        return result

    child_results = [
        _evaluate_node(cond, profile_data, field_notes, trace) for cond in node.conditions
    ]

    if node.logic == "AND":
        if T.FAIL in child_results:
            return T.FAIL
        if T.UNKNOWN in child_results:
            return T.UNKNOWN
        return T.PASS

    if node.logic == "OR":
        if T.PASS in child_results:
            return T.PASS
        if T.UNKNOWN in child_results:
            return T.UNKNOWN
        return T.FAIL

    # node.logic == "NOT"
    inner = child_results[0]
    if inner == T.PASS:
        return T.FAIL
    if inner == T.FAIL:
        return T.PASS
    return T.UNKNOWN


def decide(rule: Rule, profile: Profile) -> dict[str, Any]:
    """Evaluate a Rule against a Profile and return status with per-leaf traces."""
    profile_data, field_notes = derive_profile_fields(profile)

    eligibility_trace: list[dict[str, Any]] = []
    eligibility_result = _evaluate_node(
        rule.eligibility, profile_data, field_notes, eligibility_trace
    )

    exclusion_trace: list[dict[str, Any]] = []
    exclusion_results = [
        _evaluate_node(excl, profile_data, field_notes, exclusion_trace)
        for excl in rule.exclusions
    ]

    manual_review_trace: list[dict[str, Any]] = []
    manual_review_results = [
        _evaluate_node(cond, profile_data, field_notes, manual_review_trace)
        for cond in rule.manual_review_if
    ]

    if eligibility_result == T.FAIL or any(res == T.PASS for res in exclusion_results):
        status = "INELIGIBLE"
    elif rule.requires_manual_review or any(res == T.PASS for res in manual_review_results):
        status = "MANUAL_REVIEW"
    elif eligibility_result == T.UNKNOWN or any(res == T.UNKNOWN for res in exclusion_results):
        status = "INSUFFICIENT_INFORMATION"
    else:
        status = "ELIGIBLE"

    return {
        "scheme_id": rule.scheme_id,
        "version": rule.policy_version,
        "status": status,
        "eligibility_trace": eligibility_trace,
        "exclusion_trace": exclusion_trace,
        "manual_review_trace": manual_review_trace,
    }
