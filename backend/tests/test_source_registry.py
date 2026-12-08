"""Unit tests for SourceDoc validation and scripts/register_source.py registry."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import ValidationError

from app.config import REPO_ROOT
from app.models.source_doc import SourceDoc


def _load_register_source_module() -> ModuleType:
    """Import scripts/register_source.py by path without PYTHONPATH hacks."""
    script_path = REPO_ROOT / "scripts" / "register_source.py"
    spec = importlib.util.spec_from_file_location("register_source", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_source_doc_rejects_non_relative_or_bad_sha() -> None:
    """SourceDoc validates relative POSIX paths and 64-char sha256 digests."""
    with pytest.raises(ValidationError):
        SourceDoc(
            document_id="doc1",
            scheme_id="PM-KISAN",
            title="Guidelines",
            url="https://example.gov.in/doc.pdf",
            issuing_authority="MoA",
            effective_date=date(2024, 1, 1),
            fetched_on=date(2026, 12, 8),
            sha256="not-a-sha",
            local_path="data/raw/doc.pdf",
        )

    with pytest.raises(ValidationError):
        SourceDoc(
            document_id="doc1",
            scheme_id="PM-KISAN",
            title="Guidelines",
            url="https://example.gov.in/doc.pdf",
            issuing_authority="MoA",
            effective_date=date(2024, 1, 1),
            fetched_on=date(2026, 12, 8),
            sha256="a" * 64,
            local_path="/abs/path/doc.pdf",
        )


def test_register_source_sha256_and_idempotency(tmp_path: Path) -> None:
    """register_source computes sha256, writes UTF-8 JSON, and is idempotent."""
    mod = _load_register_source_module()

    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    doc_file = raw_dir / "pm_kisan_guidelines.pdf"
    content = b"%PDF-1.4\nPM-KISAN official text\n"
    doc_file.write_bytes(content)
    expected_sha = hashlib.sha256(content).hexdigest()

    sources_json = tmp_path / "data" / "sources.json"

    first = mod.register_source(
        doc_file,
        url="https://pmkisan.gov.in/Documents/Guidelines.pdf",
        authority="Ministry of Agriculture",
        scheme_id="PM-KISAN",
        title="PM-KISAN మార్గదర్శకాలు ₹6000",
        effective_date=date(2019, 2, 24),
        fetched_on=date(2026, 12, 8),
        repo_root=tmp_path,
        sources_path=sources_json,
    )

    assert first.sha256 == expected_sha
    assert first.local_path == "data/raw/pm_kisan_guidelines.pdf"
    assert doc_file.exists()

    # Re-registering the same file/document_id updates in place without duplicating
    second = mod.register_source(
        doc_file,
        url="https://pmkisan.gov.in/Documents/Guidelines_v2.pdf",
        authority="Ministry of Agriculture",
        scheme_id="PM-KISAN",
        title="PM-KISAN మార్గదర్శకాలు ₹6000 (Updated)",
        effective_date=date(2019, 2, 24),
        fetched_on=date(2026, 12, 8),
        repo_root=tmp_path,
        sources_path=sources_json,
    )

    raw_text = sources_json.read_text(encoding="utf-8")
    assert "₹6000" in raw_text
    assert "మార్గదర్శకాలు" in raw_text

    records = json.loads(raw_text)
    assert len(records) == 1
    assert records[0]["document_id"] == second.document_id
    assert records[0]["url"] == "https://pmkisan.gov.in/Documents/Guidelines_v2.pdf"
    assert records[0]["sha256"] == expected_sha
    assert records[0]["local_path"] == "data/raw/pm_kisan_guidelines.pdf"
