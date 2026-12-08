"""Load and validate versioned policy rule JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from app.models.rules import Group, Leaf, Rule


def _iter_leaves(node: Leaf | Group) -> list[Leaf]:
    """Collect all Leaf nodes recursively from a Leaf or Group."""
    if isinstance(node, Leaf):
        return [node]
    leaves: list[Leaf] = []
    for cond in node.conditions:
        leaves.extend(_iter_leaves(cond))
    return leaves


def find_missing_sources(rule: Rule) -> list[str]:
    """Return field names of any Leaf in eligibility or exclusions missing a source anchor."""
    nodes: list[Leaf | Group] = [rule.eligibility, *rule.exclusions]
    missing: list[str] = []
    for node in nodes:
        for leaf in _iter_leaves(node):
            if leaf.source is None:
                missing.append(leaf.field)
    return missing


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
