"""Unit tests for loading and validating rule JSON directories."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.rules_io import load_rules


def _valid_rule_payload(*, with_source: bool) -> dict[str, object]:
    """Build a JSON-serializable Rule payload."""
    leaf: dict[str, object] = {
        "field": "annual_family_income",
        "operator": "<=",
        "value": 200000,
    }
    if with_source:
        leaf["source"] = {
            "document_id": "doc-1",
            "page": 1,
            "clause": "2.1",
            "quote": "వార్షిక ఆదాయం ₹2,00,000 మించకూడదు.",
        }
    return {
        "scheme_id": "AP-TEST",
        "scheme_name": "రైతు భరోసా",
        "policy_version": "2026.1",
        "effective_from": "2026-01-01",
        "effective_to": None,
        "jurisdiction": "Andhra Pradesh",
        "status": "active",
        "requires_manual_review": False,
        "eligibility": {
            "logic": "AND",
            "conditions": [leaf],
        },
        "exclusions": [],
    }


def test_load_rules_valid_utf8_directory(tmp_path: Path) -> None:
    """Valid rule files load cleanly with UTF-8 characters preserved."""
    (tmp_path / ".gitkeep").write_text("", encoding="utf-8")
    rule_file = tmp_path / "ap_test.json"
    rule_file.write_text(
        json.dumps(_valid_rule_payload(with_source=True), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    rules = load_rules(tmp_path, require_sources=True)
    assert len(rules) == 1
    assert rules[0].scheme_name == "రైతు భరోసా"


def test_load_rules_error_names_invalid_json_file(tmp_path: Path) -> None:
    """Malformed JSON errors include the offending file name."""
    bad_file = tmp_path / "broken_syntax.json"
    bad_file.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(ValueError, match="broken_syntax.json"):
        load_rules(tmp_path)


def test_load_rules_error_names_invalid_schema_file(tmp_path: Path) -> None:
    """Pydantic validation errors include the offending file name."""
    payload = _valid_rule_payload(with_source=False)
    payload["effective_to"] = "2025-01-01"  # before effective_from 2026-01-01
    bad_file = tmp_path / "invalid_dates.json"
    bad_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="invalid_dates.json"):
        load_rules(tmp_path)


def test_load_rules_requires_sources_for_published(tmp_path: Path) -> None:
    """Published rule check fails and names the file when a Leaf lacks a source."""
    missing_src = tmp_path / "missing_source.json"
    missing_src.write_text(
        json.dumps(_valid_rule_payload(with_source=False)),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing_source.json"):
        load_rules(tmp_path, require_sources=True)
