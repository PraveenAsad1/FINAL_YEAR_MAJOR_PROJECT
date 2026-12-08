"""Cross-platform path and environment configuration."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
RULES_DIR: Path = REPO_ROOT / "rules"
DATA_DIR: Path = REPO_ROOT / "data"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    database_url: str = ""


def get_settings() -> Settings:
    """Return a freshly loaded Settings instance."""
    return Settings()
