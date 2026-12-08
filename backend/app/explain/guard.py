"""Pure validation of constrained explainer output."""

from __future__ import annotations

import json
import re
from typing import Any

_STATUS_PATTERN = re.compile(
    r"\b(not\s+eligible|ineligible|manual\s+review|"
    r"insufficient\s+information|eligible)\b",
    re.IGNORECASE,
)
_NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)*")
_STATUS_LABELS = {
    "eligible": "ELIGIBLE",
    "ineligible": "INELIGIBLE",
    "not eligible": "INELIGIBLE",
    "manual review": "MANUAL_REVIEW",
    "insufficient information": "INSUFFICIENT_INFORMATION",
}


def validate_explanation(
    output: Any,
    facts: dict[str, Any],
) -> dict[str, Any] | None:
    """Return a safe explanation, or None when output violates the contract."""
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except json.JSONDecodeError:
            return None
    if not isinstance(output, dict) or set(output) != {"summary", "criteria"}:
        return None
    if not isinstance(output["summary"], str) or len(output["summary"].split()) > 120:
        return None
    disclaimer = output["summary"].lower()
    if (
        "self-declared information" not in disclaimer
        or "not an official approval" not in disclaimer
    ):
        return None
    criteria = output["criteria"]
    traces = facts.get("traces", [])
    if not isinstance(criteria, list) or not isinstance(traces, list):
        return None
    if any(
        not isinstance(item, dict)
        or set(item) != {"field", "text"}
        or not isinstance(item["field"], str)
        or not isinstance(item["text"], str)
        for item in criteria
    ):
        return None
    if [item["field"] for item in criteria] != [item.get("field") for item in traces]:
        return None

    all_text = " ".join(
        [output["summary"], *(item["text"] for item in criteria)]
    ).replace("_", " ")
    expected_status = facts.get("status")
    if expected_status not in {
        "ELIGIBLE",
        "INELIGIBLE",
        "MANUAL_REVIEW",
        "INSUFFICIENT_INFORMATION",
    }:
        return None
    if any(
        _STATUS_LABELS[match.group(0).lower()] != expected_status
        for match in _STATUS_PATTERN.finditer(all_text)
    ):
        return None

    allowed_numbers = set(
        _NUMBER_PATTERN.findall(json.dumps(facts, ensure_ascii=False, default=str))
    )
    output_numbers = _NUMBER_PATTERN.findall(all_text)
    if any(number not in allowed_numbers for number in output_numbers):
        return None
    return output
