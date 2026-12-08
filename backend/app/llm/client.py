"""Thin Groq SDK client with JSON mode and cached responses."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import get_settings
from app.llm.cache import cached_chat_json


class LLMClient(Protocol):
    """Interface for injectable JSON chat clients."""

    def chat_json(self, system: str, user: str) -> dict[str, Any]: ...


def chat_json(system: str, user: str) -> dict[str, Any]:
    """Call Groq in JSON mode, retry transient SDK errors, and cache the result."""
    settings = get_settings()
    if not settings.groq_api_key.strip():
        raise RuntimeError("GROQ_API_KEY is missing; configure it to use the Groq client.")

    def generate() -> dict[str, Any]:
        try:
            from groq import Groq
        except ImportError as exc:
            raise RuntimeError("Install the optional backend[llm] extra to use Groq.") from exc

        response = Groq(
            api_key=settings.groq_api_key,
            timeout=30.0,
            max_retries=2,
        ).chat.completions.create(
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if not content:
            raise ValueError("Groq returned an empty JSON response.")
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("Groq response must be a JSON object.")
        return parsed

    return cached_chat_json(settings.groq_model, system, user, generate)
