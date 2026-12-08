"""Tests for cross-platform UTF-8 JSON handling and path configuration."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.config import DATA_DIR, REPO_ROOT, RULES_DIR
from app.models.rules import Group, Leaf, Rule, Source


def test_rule_json_utf8_round_trip(tmp_path: Path) -> None:
    """Round-trip a Rule containing '₹' and Telugu text using UTF-8 and ensure_ascii=False."""
    quote_text = "రైతు భరోసా పథకం: వార్షిక ఆదాయం ₹2,00,000 మించకూడదు."
    rule = Rule(
        scheme_id="AP-RB-01",
        scheme_name="రైతు భరోసా (Rythu Bharosa)",
        policy_version="2026.1",
        effective_from=date(2026, 1, 1),
        jurisdiction="Andhra Pradesh",
        status="active",
        eligibility=Group(
            logic="AND",
            conditions=[
                Leaf(
                    field="annual_family_income",
                    operator="<=",
                    value=200_000,
                    source=Source(
                        document_id="go-ms-12",
                        page=1,
                        clause="2(a)",
                        quote=quote_text,
                    ),
                )
            ],
        ),
    )

    out_path = tmp_path / "rule_utf8.json"
    serialized = json.dumps(rule.model_dump(mode="json"), ensure_ascii=False, indent=2)
    out_path.write_text(serialized, encoding="utf-8")

    raw_text = out_path.read_text(encoding="utf-8")
    assert "₹" in raw_text
    assert "రైతు భరోసా" in raw_text

    loaded = Rule.model_validate(json.loads(raw_text))
    assert loaded == rule
    assert loaded.eligibility.conditions[0].source is not None
    assert loaded.eligibility.conditions[0].source.quote == quote_text


def test_config_paths_resolve_from_repo_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify REPO_ROOT, RULES_DIR, and DATA_DIR do not depend on CWD."""
    monkeypatch.chdir(tmp_path)
    assert REPO_ROOT.is_dir()
    assert RULES_DIR == REPO_ROOT / "rules"
    assert DATA_DIR == REPO_ROOT / "data"
    assert RULES_DIR.is_dir()
    assert DATA_DIR.is_dir()
