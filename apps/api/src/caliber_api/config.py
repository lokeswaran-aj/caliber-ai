"""Configuration settings for the Caliber AI FastAPI backend."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

WORKSPACE_ROOT = Path(__file__).resolve().parents[4]


class ApiSettings(BaseSettings):
    """Runtime settings loaded from repo-root .env and process environment."""

    model_config = SettingsConfigDict(
        env_file=WORKSPACE_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    database_url: str = "postgresql://caliber:caliber@127.0.0.1:5432/caliber_ai"
    better_auth_url: str = "http://localhost:3000"
    better_auth_jwks_url: str | None = None
    api_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    db_connect_timeout_sec: int = 5

    # Object Storage (fake-gcs-server locally; unset STORAGE_EMULATOR_HOST in GCP)
    gcs_bucket_name: str = "caliber-ai-local"
    storage_emulator_host: str | None = None

    # Redis + ARQ background worker
    redis_url: str = "redis://127.0.0.1:6379/0"

    # External AI / scraping credentials
    sarvam_api_key: str | None = None
    sarvam_debrief_model: str = "bulbul:v4-pro"
    sarvam_debrief_speaker: str = "sanchita_en_social"
    firecrawl_api_key: str | None = None

    # LiveKit & internal agent callbacks
    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: str | None = None
    livekit_agent_name: str = "caliber-interviewer"
    livekit_agent_deployment: str = ""
    internal_api_secret: str | None = None
    reconnect_grace_seconds: int = 60

    # Intake & concurrency limits
    max_pdf_upload_bytes: int = 10 * 1024 * 1024
    max_active_jobs_per_user: int = 3

    @field_validator(
        "better_auth_url",
        "better_auth_jwks_url",
        "storage_emulator_host",
        "livekit_url",
        mode="after",
    )
    @classmethod
    def _strip_trailing_slash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().rstrip("/")
        return cleaned or None

    @field_validator("api_cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip().rstrip("/") for origin in value if str(origin).strip()]
        raise TypeError("API_CORS_ORIGINS must be a comma-separated string or list of strings.")

    @property
    def sqlalchemy_database_url(self) -> str:
        """Normalize standard postgresql:// URLs to use psycopg3 for async SQLAlchemy & Alembic."""
        url = self.database_url.strip()
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        return url

    @property
    def resolved_jwks_url(self) -> str:
        """Return explicit JWKS URL override or default Better Auth JWKS endpoint."""
        if self.better_auth_jwks_url:
            return self.better_auth_jwks_url
        return f"{self.better_auth_url}/api/auth/jwks"


@lru_cache(maxsize=1)
def get_settings() -> ApiSettings:
    """Return cached API settings."""
    return ApiSettings()
