"""Counterfactuals describe which declared facts block eligibility;
they are not advice to change declared information.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from itertools import combinations
from typing import Any

from pydantic import ValidationError

from app.engine.evaluator import T, decide
from app.models.profile import Profile
from app.models.rules import Rule

IMMUTABLE_FIELDS: frozenset[str] = frozenset(
    {
        "date_of_birth",
        "age",
        "state",
        "gender",
        "category",
        "is_new_beneficiary",
        "owned_land_on_2019_02_01",
    }
)

_MAX_PAIR_COMBINATIONS = 20


def _is_num(value: Any) -> bool:
    """Return True for int/float excluding bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _blocking_entries(result: dict[str, Any]) -> list[tuple[dict[str, Any], bool]]:
    """Collect (trace_entry, negate) pairs for blocking or unknown leaves."""
    entries: list[tuple[dict[str, Any], bool]] = []
    for entry in result.get("eligibility_trace", []):
        if entry["result"] in (T.FAIL, T.UNKNOWN):
            entries.append((entry, False))
    for entry in result.get("exclusion_trace", []):
        if entry["result"] in (T.PASS, T.UNKNOWN):
            entries.append((entry, True))
    for entry in result.get("manual_review_trace", []):
        if entry["result"] == T.UNKNOWN:
            entries.append((entry, True))
    return entries


def _different_scalar(value: Any) -> list[Any]:
    """Return a valid value distinct from value for negating equality."""
    if isinstance(value, bool):
        return [not value]
    if _is_num(value):
        return [value + 1]
    if isinstance(value, str):
        return ["__other__" if value != "__other__" else "__alt__"]
    if isinstance(value, date):
        return [value + timedelta(days=1)]
    return []


def _candidates_for_entry(entry: dict[str, Any], *, negate: bool) -> list[Any]:
    """Generate candidate replacement values for a single leaf trace entry."""
    operator = entry["operator"]
    required = entry["required"]

    if not negate:
        if operator == "==":
            return [required]
        if operator == "!=":
            return _different_scalar(required)
        if operator == ">=":
            return [required] if _is_num(required) else []
        if operator == ">":
            return [required + 1] if _is_num(required) else []
        if operator == "<=":
            return [required] if _is_num(required) else []
        if operator == "<":
            return [required - 1] if _is_num(required) else []
        if operator == "in" and isinstance(required, (list, tuple, set, frozenset)):
            if isinstance(required, (set, frozenset)):
                return sorted(required, key=repr)
            return list(required)
        return []

    # Negate: make an exclusion / manual_review leaf evaluate to FAIL
    if operator == "==":
        return _different_scalar(required)
    if operator == "!=":
        return [required]
    if operator == ">=":
        return [required - 1] if _is_num(required) else []
    if operator == ">":
        return [required] if _is_num(required) else []
    if operator == "<=":
        return [required + 1] if _is_num(required) else []
    if operator == "<":
        return [required] if _is_num(required) else []
    if operator == "in" and isinstance(required, (list, tuple, set, frozenset)):
        items = list(required)
        if items and all(isinstance(x, str) for x in items):
            return ["__other__"]
        if items and all(_is_num(x) for x in items):
            return [max(items) + 1]
    return []


def _with_updates(profile: Profile, updates: dict[str, Any]) -> Profile | None:
    """Return a validated copy of profile with updates applied, or None if invalid."""
    try:
        payload = profile.model_dump()
        payload.update(updates)
        return Profile.model_validate(payload)
    except ValidationError:
        return None


def _build_result(changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Construct a counterfactual entry with deterministic actionability flag."""
    actionable = not any(change["field"] in IMMUTABLE_FIELDS for change in changes)
    note = (
        "Counterfactual describes blocking facts only; not advice to alter declared data."
        if actionable
        else "Includes immutable fact(s); counterfactual describes blocking facts only."
    )
    return {
        "changes": changes,
        "resulting_status": "ELIGIBLE",
        "actionable": actionable,
        "note": note,
    }


def missing_fields(rule: Rule, profile: Profile) -> list[str]:
    """Return missing fields for INSUFFICIENT_INFORMATION, ordered by leaf frequency."""
    initial = decide(rule, profile)
    if initial["status"] != "INSUFFICIENT_INFORMATION":
        return []

    counts: Counter[str] = Counter()
    for trace_key in ("eligibility_trace", "exclusion_trace", "manual_review_trace"):
        for entry in initial[trace_key]:
            if entry["result"] == T.UNKNOWN and entry["actual"] is None:
                counts[entry["field"]] += 1

    return [field for field, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def counterfactuals(
    rule: Rule,
    profile: Profile,
    max_results: int = 5,
) -> list[dict[str, Any]]:
    """Compute minimal counterfactual changes that would yield ELIGIBLE."""
    if max_results <= 0:
        return []

    initial = decide(rule, profile)
    if initial["status"] not in ("INELIGIBLE", "INSUFFICIENT_INFORMATION"):
        return []

    current_values = profile.to_flat_dict()
    candidates_by_field: dict[str, list[Any]] = {}
    seen_pairs: set[tuple[str, str]] = set()

    for entry, negate in _blocking_entries(initial):
        field = entry["field"]
        current_val = current_values.get(field)
        for cand in _candidates_for_entry(entry, negate=negate):
            if cand == current_val and field in current_values:
                continue
            dedup_key = (field, repr(cand))
            if dedup_key in seen_pairs:
                continue
            seen_pairs.add(dedup_key)
            candidates_by_field.setdefault(field, []).append(cand)

    ordered_fields = sorted(candidates_by_field)
    single_options: list[tuple[str, Any]] = [
        (field, cand)
        for field in ordered_fields
        for cand in candidates_by_field[field]
    ]

    found: list[dict[str, Any]] = []
    for field, cand in single_options:
        candidate_profile = _with_updates(profile, {field: cand})
        if candidate_profile is None:
            continue
        if decide(rule, candidate_profile)["status"] == "ELIGIBLE":
            found.append(
                _build_result(
                    [{"field": field, "from": current_values.get(field), "to": cand}]
                )
            )

    if not found:
        pair_count = 0
        for field_a, field_b in combinations(ordered_fields, 2):
            for cand_a in candidates_by_field[field_a]:
                for cand_b in candidates_by_field[field_b]:
                    if pair_count >= _MAX_PAIR_COMBINATIONS:
                        break
                    pair_count += 1
                    candidate_profile = _with_updates(
                        profile, {field_a: cand_a, field_b: cand_b}
                    )
                    if candidate_profile is None:
                        continue
                    if decide(rule, candidate_profile)["status"] == "ELIGIBLE":
                        found.append(
                            _build_result(
                                [
                                    {
                                        "field": field_a,
                                        "from": current_values.get(field_a),
                                        "to": cand_a,
                                    },
                                    {
                                        "field": field_b,
                                        "from": current_values.get(field_b),
                                        "to": cand_b,
                                    },
                                ]
                            )
                        )
                if pair_count >= _MAX_PAIR_COMBINATIONS:
                    break
            if pair_count >= _MAX_PAIR_COMBINATIONS:
                break

    found.sort(
        key=lambda item: (
            len(item["changes"]),
            tuple(c["field"] for c in item["changes"]),
            tuple(repr(c["to"]) for c in item["changes"]),
        )
    )
    return found[:max_results]
