"""Pydantic v2 model for registered policy source documents."""

from __future__ import annotations

from datetime import date
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, field_validator


class SourceDoc(BaseModel):
    """Metadata record for an ingested policy document stored in data/sources.json."""

    document_id: str
    scheme_id: str
    title: str
    url: str
    issuing_authority: str
    effective_date: date
    fetched_on: date
    sha256: str
    local_path: str

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        """Ensure sha256 is a 64-character lowercase hex digest."""
        normalized = value.strip().lower()
        if len(normalized) != 64 or any(ch not in "0123456789abcdef" for ch in normalized):
            raise ValueError("sha256 must be a 64-character hexadecimal digest.")
        return normalized

    @field_validator("local_path")
    @classmethod
    def validate_local_path(cls, value: str) -> str:
        """Ensure local_path is relative to repo root using POSIX forward slashes."""
        if "\\" in value:
            value = value.replace("\\", "/")
        posix = PurePosixPath(value)
        if posix.is_absolute() or value.startswith("/") or (len(value) >= 2 and value[1] == ":"):
            raise ValueError("local_path must be relative to the repository root.")
        if ".." in posix.parts:
            raise ValueError("local_path must not traverse outside the repository root.")
        if Path(posix).as_posix() in ("", "."):
            raise ValueError("local_path must not be empty.")
        return posix.as_posix()
