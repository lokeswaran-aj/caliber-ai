"""Environment and path configuration for the Caliber AI voice interviewer.

Model IDs, voice parameters, VAD, and turn-handling settings live directly in
`caliber_agent.server` so the entire voice pipeline can be read in one place.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_workspace_root() -> Path:
    """Locate the monorepo root containing the uv workspace pyproject.toml."""
    for parent in Path(__file__).resolve().parents:
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and "[tool.uv.workspace]" in pyproject.read_text(encoding="utf-8"):
            return parent
    return Path.cwd()


WORKSPACE_ROOT = _find_workspace_root()
_DEFAULT_ENV_FILE = WORKSPACE_ROOT / ".env"

# Load repo-root .env once so LiveKit SDK/CLI credentials are available in os.environ.
load_dotenv(_DEFAULT_ENV_FILE)


def _resolve_path(raw: str) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else WORKSPACE_ROOT / path


class AgentSettings(BaseSettings):
    """Sarvam API key, optional voice override, and local paths loaded from `.env`."""

    model_config = SettingsConfigDict(
        env_file=_DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Validated before starting a live session; LiveKit credentials are read by the SDK from env.
    sarvam_api_key: str = ""

    # Optional voice override (defaults to "sanchita_en_social" in server.py)
    sarvam_tts_speaker: str = ""

    # Internal FastAPI integration & LiveKit dispatch/reconnect settings
    api_base_url: str = ""
    internal_api_secret: str = ""
    livekit_agent_name: str = "caliber-interviewer"
    reconnect_grace_seconds: int = 60

    # Local fixture and recording output paths
    interview_fixture_path: str = ".local_fixtures/brief.json"
    runs_dir: str = ".local_runs"

    def resolved_fixture_path(self) -> Path:
        """Resolve fixture path relative to the workspace root when not absolute."""
        return _resolve_path(self.interview_fixture_path)

    def resolved_runs_dir(self) -> Path:
        """Resolve local session export directory relative to the workspace root."""
        return _resolve_path(self.runs_dir)


def get_settings() -> AgentSettings:
    """Load fresh settings from environment and .env."""
    return AgentSettings()
