"""Disk cache for JSON LLM responses."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.config import DATA_DIR


def cache_key(model: str, system: str, user: str) -> str:
    """Return the deterministic cache key for an LLM request."""
    return hashlib.sha256((model + system + user).encode("utf-8")).hexdigest()


def cached_chat_json(
    model: str,
    system: str,
    user: str,
    generate: Callable[[], dict[str, Any]],
    *,
    bypass: bool = False,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Return a cached response or generate and persist it as UTF-8 JSON."""
    if bypass:
        return generate()

    cache_root = cache_dir or DATA_DIR / "processed" / "llm_cache"
    path = cache_root / f"{cache_key(model, system, user)}.json"
    if path.is_file():
        cached = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(cached, dict):
            raise ValueError(f"Cached LLM response is not a JSON object: {path}")
        return cached

    response = generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(response, ensure_ascii=False),
        encoding="utf-8",
    )
    return response
