"""Unit tests for loading and validating rule JSON directories."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.rules_io import load_rule_file, load_rules, verify_rule_quotes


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


def _write_sample_rule(directory: Path, quote: str) -> Path:
    payload = _valid_rule_payload(with_source=True)
    payload["eligibility"]["conditions"][0]["source"]["quote"] = quote  # type: ignore[index]
    rule_path = directory / "sample.json"
    rule_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return rule_path


def test_verify_rule_quotes_skip_vs_strict_without_pymupdf(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing PyMuPDF warns on gold (strict=False) and fails on published (strict=True)."""
    rule_path = _write_sample_rule(tmp_path, "sample quote")
    rule = load_rule_file(rule_path)
    sources_path = tmp_path / "sources.json"

    def _raise_import_error(name: str) -> object:
        if name == "pymupdf":
            raise ImportError("No module named 'pymupdf'")
        return importlib.import_module(name)

    monkeypatch.setattr(importlib, "import_module", _raise_import_error)

    warnings = verify_rule_quotes(
        [rule], sources_path=sources_path, repo_root=tmp_path, strict=False
    )
    assert len(warnings) == 1
    assert warnings[0].startswith("SKIP")

    with pytest.raises(ValueError, match="PyMuPDF"):
        verify_rule_quotes([rule], sources_path=sources_path, repo_root=tmp_path, strict=True)


def test_verify_rule_quotes_whitespace_collapse_and_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quote check collapses whitespace and fails on mismatch when PDF & PyMuPDF exist."""
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    pdf_file = raw_dir / "doc.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n")

    sources_path = tmp_path / "sources.json"
    sources_path.write_text(
        json.dumps(
            [
                {
                    "document_id": "doc-1",
                    "scheme_id": "AP-TEST",
                    "title": "Test Doc",
                    "url": "https://example.gov.in/doc.pdf",
                    "issuing_authority": "Dept",
                    "effective_date": "2026-01-01",
                    "fetched_on": "2026-12-08",
                    "sha256": "a" * 64,
                    "local_path": "data/raw/doc.pdf",
                }
            ]
        ),
        encoding="utf-8",
    )

    class _FakePage:
        def get_text(self) -> str:
            return "వార్షిక   ఆదాయం\n₹2,00,000   మించకూడదు."

    class _FakePdf:
        def __enter__(self) -> _FakePdf:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def __len__(self) -> int:
            return 1

        def __getitem__(self, idx: int) -> _FakePage:
            assert idx == 0
            return _FakePage()

    fake_pymupdf = SimpleNamespace(open=lambda _path: _FakePdf())
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name: fake_pymupdf if name == "pymupdf" else importlib.import_module(name),
    )

    good_rule = load_rule_file(_write_sample_rule(tmp_path, "వార్షిక ఆదాయం ₹2,00,000 మించకూడదు."))
    assert (
        verify_rule_quotes([good_rule], sources_path=sources_path, repo_root=tmp_path, strict=True)
        == []
    )

    bad_rule = load_rule_file(_write_sample_rule(tmp_path, "quote not in document"))
    with pytest.raises(ValueError, match="Quote mismatch"):
        verify_rule_quotes([bad_rule], sources_path=sources_path, repo_root=tmp_path, strict=True)
