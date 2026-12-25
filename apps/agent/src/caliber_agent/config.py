"""Environment and path configuration for the Caliber AI voice interviewer.

Model IDs, voice parameters, VAD, and turn-handling settings live directly in
`caliber_agent.server` so the entire voice pipeline can be read in one place.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def find_workspace_root() -> Path:
    """Locate the monorepo root containing the uv workspace pyproject.toml."""
    for parent in Path(__file__).resolve().parents:
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and "[tool.uv.workspace]" in pyproject.read_text(encoding="utf-8"):
            return parent
    return Path.cwd()


_DEFAULT_ENV_FILE = find_workspace_root() / ".env"


class AgentSettings(BaseSettings):
    """Credentials, optional voice override, and local paths loaded from `.env`."""

    model_config = SettingsConfigDict(
        env_file=_DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API credentials (loaded from .env; validated when starting a live session)
    sarvam_api_key: str = ""
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""

    # Optional voice override (defaults to "sanchita_en_social" in server.py)
    sarvam_tts_speaker: str = ""

    # Local fixture and recording output paths
    interview_fixture_path: str = ".local_fixtures/brief.json"
    runs_dir: str = ".local_runs"

    def resolved_fixture_path(self) -> Path:
        """Resolve fixture path relative to the workspace root when not absolute."""
        path = Path(self.interview_fixture_path)
        return path if path.is_absolute() else find_workspace_root() / path

    def resolved_runs_dir(self) -> Path:
        """Resolve local session export directory relative to the workspace root."""
        path = Path(self.runs_dir)
        return path if path.is_absolute() else find_workspace_root() / path


def get_settings() -> AgentSettings:
    """Load fresh settings from environment and .env."""
    return AgentSettings()
