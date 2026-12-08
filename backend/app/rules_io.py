"""Load and validate versioned policy rule JSON files and source quotes."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

from pydantic import ValidationError

from app.models.rules import Group, Leaf, Rule
from app.models.source_doc import SourceDoc


def _iter_leaves(node: Leaf | Group) -> list[Leaf]:
    """Collect all Leaf nodes recursively from a Leaf or Group."""
    if isinstance(node, Leaf):
        return [node]
    leaves: list[Leaf] = []
    for cond in node.conditions:
        leaves.extend(_iter_leaves(cond))
    return leaves


def iter_rule_leaves(rule: Rule) -> list[Leaf]:
    """Collect all Leaf nodes from eligibility, exclusions, and manual_review_if."""
    nodes: list[Leaf | Group] = [rule.eligibility, *rule.exclusions, *rule.manual_review_if]
    leaves: list[Leaf] = []
    for node in nodes:
        leaves.extend(_iter_leaves(node))
    return leaves


def find_missing_sources(rule: Rule) -> list[str]:
    """Return field names of any Leaf in a Rule missing a source anchor."""
    return [leaf.field for leaf in iter_rule_leaves(rule) if leaf.source is None]


def load_rule_file(path: Path) -> Rule:
    """Load and validate a single rule JSON file, including the file name on error."""
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        return Rule.model_validate(data)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"Invalid rule file '{path.name}': {exc}") from exc


def load_rules(directory: Path, *, require_sources: bool = False) -> list[Rule]:
    """Load and validate all *.json rule files in directory using UTF-8."""
    dir_path = Path(directory)
    if not dir_path.is_dir():
        raise FileNotFoundError(f"Rules directory not found: {dir_path}")

    rules: list[Rule] = []
    for path in sorted(dir_path.glob("*.json")):
        rule = load_rule_file(path)
        if require_sources:
            missing = find_missing_sources(rule)
            if missing:
                fields = ", ".join(missing)
                raise ValueError(
                    f"Published rule file '{path.name}' has Leaf condition(s) "
                    f"missing a source anchor: {fields}"
                )
        rules.append(rule)
    return rules


def load_source_registry(sources_path: Path) -> dict[str, SourceDoc]:
    """Load data/sources.json keyed by document_id, or return {} if missing/empty."""
    if not sources_path.is_file():
        return {}
    raw = sources_path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    items = json.loads(raw)
    docs = [SourceDoc.model_validate(item) for item in items]
    return {doc.document_id: doc for doc in docs}


def _collapse_ws(text: str) -> str:
    """Collapse all whitespace runs to single spaces."""
    return " ".join(text.split())


def verify_rule_quotes(
    rules: list[Rule],
    *,
    sources_path: Path,
    repo_root: Path,
    strict: bool,
) -> list[str]:
    """Verify source quotes against registered PDF pages when PyMuPDF is installed.

    When strict=True (published rules), missing PyMuPDF, unregistered document_id,
    or missing PDF fails with ValueError. When strict=False (gold rules), returns a
    one-line SKIP warning per missing prerequisite and still fails on quote mismatch.
    """
    sourced_leaves = [
        (rule, leaf)
        for rule in rules
        for leaf in iter_rule_leaves(rule)
        if leaf.source is not None
    ]
    if not sourced_leaves:
        return []

    try:
        pymupdf = importlib.import_module("pymupdf")
    except ImportError as exc:
        if strict:
            raise ValueError(
                "Published quote check failed: PyMuPDF is not installed (install backend[ingest])."
            ) from exc
        return [
            "SKIP quote check for gold rules: PyMuPDF is not installed (install backend[ingest])."
        ]

    registry = load_source_registry(sources_path)
    page_cache: dict[tuple[str, int], str] = {}
    warnings: list[str] = []
    seen_warnings: set[str] = set()

    def _warn_or_fail(doc_id: str, reason: str) -> None:
        if strict:
            raise ValueError(f"Published quote check failed for '{doc_id}': {reason}")
        msg = f"SKIP quote check for gold doc '{doc_id}': {reason}"
        if msg not in seen_warnings:
            seen_warnings.add(msg)
            warnings.append(msg)

    for rule, leaf in sourced_leaves:
        src = leaf.source
        assert src is not None
        doc = registry.get(src.document_id)
        if doc is None:
            _warn_or_fail(src.document_id, "not registered in data/sources.json.")
            continue

        pdf_path = repo_root / doc.local_path
        if not pdf_path.is_file():
            _warn_or_fail(src.document_id, f"PDF not found at {doc.local_path}.")
            continue

        cache_key = (src.document_id, src.page)
        if cache_key not in page_cache:
            with pymupdf.open(pdf_path) as pdf:
                if src.page < 1 or src.page > len(pdf):
                    raise ValueError(
                        f"Page {src.page} out of range for '{src.document_id}' "
                        f"({len(pdf)} page(s)) in '{rule.scheme_id}'."
                    )
                page_cache[cache_key] = _collapse_ws(pdf[src.page - 1].get_text())

        if _collapse_ws(src.quote) not in page_cache[cache_key]:
            raise ValueError(
                f"Quote mismatch in '{rule.scheme_id}' ({leaf.field}, "
                f"{src.document_id} p.{src.page}): {src.quote!r}"
            )

    return warnings
