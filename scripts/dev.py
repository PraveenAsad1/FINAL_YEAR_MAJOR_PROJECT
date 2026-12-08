"""Cross-platform development task runner for Policy-Aware RAG."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
BACKEND_DIR: Path = REPO_ROOT / "backend"
SCRIPTS_DIR: Path = REPO_ROOT / "scripts"


def _run(cmd: list[str], cwd: Path = REPO_ROOT) -> int:
    """Execute a subprocess command list without shell interpolation."""
    completed = subprocess.run(cmd, cwd=cwd, check=False)
    return completed.returncode


def cmd_setup(_args: argparse.Namespace, _extra: list[str]) -> int:
    """Install editable backend package with dev dependencies and ensure .env exists."""
    env_file = REPO_ROOT / ".env"
    env_example = REPO_ROOT / ".env.example"
    if not env_file.exists() and env_example.exists():
        env_file.write_text(env_example.read_text(encoding="utf-8"), encoding="utf-8")

    return _run([sys.executable, "-m", "pip", "install", "-e", f"{BACKEND_DIR}[dev]"])


def cmd_test(_args: argparse.Namespace, extra: list[str]) -> int:
    """Run pytest across the backend test suite."""
    return _run([sys.executable, "-m", "pytest", *extra], cwd=BACKEND_DIR)


def cmd_run(_args: argparse.Namespace, extra: list[str]) -> int:
    """Start the FastAPI development server via uvicorn."""
    return _run(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
            "--reload",
            *extra,
        ],
        cwd=BACKEND_DIR,
    )


def cmd_lint(_args: argparse.Namespace, extra: list[str]) -> int:
    """Run ruff checks on backend and scripts."""
    return _run(
        [sys.executable, "-m", "ruff", "check", str(BACKEND_DIR), str(SCRIPTS_DIR), *extra],
        cwd=REPO_ROOT,
    )


def cmd_validate_rules(_args: argparse.Namespace, _extra: list[str]) -> int:
    """Validate rules/published (requiring sources + quotes) and rules/gold."""
    from app.config import DATA_DIR, REPO_ROOT, RULES_DIR
    from app.rules_io import load_rules, verify_rule_quotes

    sources_path = DATA_DIR / "sources.json"
    try:
        published = load_rules(RULES_DIR / "published", require_sources=True)
        verify_rule_quotes(
            published, sources_path=sources_path, repo_root=REPO_ROOT, strict=True
        )
        gold = load_rules(RULES_DIR / "gold", require_sources=False)
        gold_warnings = verify_rule_quotes(
            gold, sources_path=sources_path, repo_root=REPO_ROOT, strict=False
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Rule validation failed: {exc}", file=sys.stderr)
        return 1

    for warning in gold_warnings:
        print(warning)
    print(f"Validated {len(published)} published rule(s) and {len(gold)} gold rule(s).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for dev tasks."""
    parser = argparse.ArgumentParser(description="Cross-platform dev tasks")
    subparsers = parser.add_subparsers(dest="command", required=True)

    setup_p = subparsers.add_parser("setup", help="Install backend[dev] and initialize .env")
    setup_p.set_defaults(func=cmd_setup)

    test_p = subparsers.add_parser("test", help="Run pytest suite")
    test_p.set_defaults(func=cmd_test)

    run_p = subparsers.add_parser("run", help="Run FastAPI app with uvicorn")
    run_p.set_defaults(func=cmd_run)

    lint_p = subparsers.add_parser("lint", help="Run ruff linter")
    lint_p.set_defaults(func=cmd_lint)

    validate_p = subparsers.add_parser(
        "validate-rules",
        help="Validate rules/published (with source anchors) and rules/gold",
    )
    validate_p.set_defaults(func=cmd_validate_rules)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for scripts/dev.py."""
    parser = build_parser()
    args, extra = parser.parse_known_args(argv)
    return int(args.func(args, extra))


if __name__ == "__main__":
    raise SystemExit(main())
