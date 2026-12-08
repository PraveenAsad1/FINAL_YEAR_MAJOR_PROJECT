"""Register a local policy document in data/sources.json without copying it."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from app.config import DATA_DIR, REPO_ROOT
from app.models.source_doc import SourceDoc


def compute_sha256(file_path: Path) -> str:
    """Compute the lowercase SHA-256 hex digest of a file."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def make_document_id(scheme_id: str, file_path: Path) -> str:
    """Build a deterministic lowercase snake_case document_id from scheme and filename."""
    raw = f"{scheme_id}_{file_path.stem}".lower()
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    return slug or "document"


def register_source(
    file_path: Path,
    *,
    url: str,
    authority: str,
    scheme_id: str,
    title: str,
    effective_date: date,
    fetched_on: date | None = None,
    document_id: str | None = None,
    repo_root: Path = REPO_ROOT,
    sources_path: Path | None = None,
) -> SourceDoc:
    """Compute sha256 and idempotently upsert a SourceDoc entry into sources.json."""
    resolved_file = Path(file_path).resolve()
    if not resolved_file.is_file():
        raise FileNotFoundError(f"Source file not found: {resolved_file}")

    resolved_root = Path(repo_root).resolve()
    try:
        rel_posix = resolved_file.relative_to(resolved_root).as_posix()
    except ValueError as exc:
        raise ValueError(
            f"Source file '{resolved_file}' must be inside repo root '{resolved_root}'."
        ) from exc

    target_sources = sources_path if sources_path is not None else DATA_DIR / "sources.json"
    doc = SourceDoc(
        document_id=document_id or make_document_id(scheme_id, resolved_file),
        scheme_id=scheme_id,
        title=title,
        url=url,
        issuing_authority=authority,
        effective_date=effective_date,
        fetched_on=fetched_on or date.today(),
        sha256=compute_sha256(resolved_file),
        local_path=rel_posix,
    )

    existing: list[SourceDoc] = []
    if target_sources.exists():
        raw_text = target_sources.read_text(encoding="utf-8").strip()
        if raw_text:
            raw_items = json.loads(raw_text)
            if not isinstance(raw_items, list):
                raise ValueError(f"Expected JSON list in '{target_sources.name}'.")
            existing = [SourceDoc.model_validate(item) for item in raw_items]

    updated = False
    for idx, item in enumerate(existing):
        if item.document_id == doc.document_id:
            existing[idx] = doc
            updated = True
            break
    if not updated:
        existing.append(doc)

    target_sources.parent.mkdir(parents=True, exist_ok=True)
    payload = [item.model_dump(mode="json") for item in existing]
    target_sources.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return doc


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for registering source documents."""
    parser = argparse.ArgumentParser(
        description="Register a policy document in data/sources.json."
    )
    parser.add_argument("file_path", type=Path, help="Path to the local document file")
    parser.add_argument("--url", required=True, help="Official source URL")
    parser.add_argument("--authority", required=True, help="Issuing authority")
    parser.add_argument("--scheme", required=True, help="Scheme ID (e.g. PM-KISAN)")
    parser.add_argument("--title", required=True, help="Document title")
    parser.add_argument(
        "--effective-date",
        required=True,
        type=date.fromisoformat,
        help="Effective date in ISO format (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--fetched-on",
        default=None,
        type=date.fromisoformat,
        help="Fetch date in ISO format (defaults to today)",
    )
    parser.add_argument(
        "--document-id",
        default=None,
        help="Optional explicit document_id (defaults to deterministic slug)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for registering a source document."""
    parser = build_parser()
    args = parser.parse_args(argv)
    doc = register_source(
        args.file_path,
        url=args.url,
        authority=args.authority,
        scheme_id=args.scheme,
        title=args.title,
        effective_date=args.effective_date,
        fetched_on=args.fetched_on,
        document_id=args.document_id,
    )
    print(f"Registered {doc.document_id} ({doc.sha256[:12]}...) -> {doc.local_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
