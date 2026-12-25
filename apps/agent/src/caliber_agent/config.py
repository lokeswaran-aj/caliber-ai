"""Runtime configuration for the Caliber AI voice interviewer."""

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
    """Typed settings loaded from environment variables and the repo-root .env file."""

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

    # Sarvam STTRealtime (saaras:v4)
    sarvam_stt_model: str = "saaras:v4"
    sarvam_stt_language: str = "en-IN"
    sarvam_stt_stream_type: str = "fast"
    sarvam_vad_min_silence_ms: int = 800
    sarvam_vad_min_speech_ms: int = 120
    sarvam_vad_sot_threshold: float = 0.6

    # Sarvam LLM (conversational low-latency variant)
    sarvam_llm_model: str = "sarvam-105b-conversations"

    # Sarvam TTS (bulbul:v4-flash)
    sarvam_tts_model: str = "bulbul:v4-flash"
    sarvam_tts_language: str = "en-IN"
    sarvam_tts_speaker: str = "dev_en_conversational"
    sarvam_tts_pace: float = 0.95
    sarvam_tts_min_buffer_size: int = 30

    # LiveKit turn handling
    endpointing_min_delay: float = 0.25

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
