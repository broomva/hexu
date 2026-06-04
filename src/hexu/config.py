"""Application configuration via pydantic-settings.

All settings can be overridden via environment variables or a .env file at the
project root. See .env.example for the canonical list.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """hexu runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LLM credentials
    gemini_api_key: str = Field(default="", description="Google AI Studio API key for Gemini")
    anthropic_api_key: str | None = Field(default=None, description="Anthropic API key (fallback)")

    # Google OAuth
    google_oauth_client_secret_path: Path = Field(
        default=Path("./client_secret.json"),
        description="Path to OAuth client secret JSON from Google Cloud Console",
    )
    google_oauth_token_path: Path = Field(
        default_factory=lambda: Path("~/.config/hexu/token.json").expanduser(),
        description="Cached OAuth token path",
    )

    # Source windows
    gmail_lookback_hours: int = Field(default=24, ge=1, le=168)
    calendar_lookahead_hours: int = Field(default=24, ge=1, le=168)
    rss_feeds: list[str] = Field(default_factory=list, description="RSS feed URLs")

    # TTS
    tts_provider: Literal["omnivoice", "sesame", "kokoro", "podcastfy"] = "podcastfy"
    podcastfy_tts_model: str = Field(
        default="edge",
        description=(
            "TTS backend Podcastfy routes to: 'edge' (free, keyless — default), "
            "'openai' (needs key + billing), 'elevenlabs', 'gemini'. Voice names "
            "must match the model (edge: en-US-AndrewNeural / en-US-AvaNeural; "
            "openai: onyx / nova)."
        ),
    )
    voice_host_a: str = Field(
        default="en-US-AndrewNeural",
        description=(
            "Voice for Host A (analytical persona). Default is a valid edge-tts "
            "voice so the out-of-box podcastfy+edge path works keyless. For "
            "omnivoice, set an OmniVoice profile_id (empty → voice-design mode); "
            "for podcastfy+openai use a name like 'onyx'."
        ),
    )
    voice_host_b: str = Field(
        default="en-US-AvaNeural",
        description=(
            "Voice for Host B (conversational persona). For omnivoice, an OmniVoice "
            "profile_id; empty → voice-design mode."
        ),
    )

    # OmniVoice Studio (local TTS backend — the self-owned keystone)
    omnivoice_base_url: str = Field(
        default="http://127.0.0.1:3900",
        description="OmniVoice Studio FastAPI backend base URL",
    )
    omnivoice_steps: int = Field(
        default=16, ge=4, le=64,
        description="Diffusion steps: 8=draft, 16=balanced, 32=quality",
    )
    omnivoice_language: str = Field(
        default="Auto",
        description="ISO 639 code or 'Auto' for detection (646 languages)",
    )
    omnivoice_speed: float = Field(
        default=1.0, ge=0.5, le=2.0,
        description="Speech speed multiplier",
    )
    omnivoice_instruct: str = Field(
        default="",
        description="Optional OmniVoice style instruction, e.g. 'narrator', 'warm'. Empty = none.",
    )

    # Output / publishing
    output_dir: Path = Field(default_factory=lambda: Path("output").resolve())
    feed_base_url: str = "http://localhost:8080/"
    storage_backend: Literal["local", "s3"] = "local"
    s3_bucket: str | None = None

    # LLM model
    llm_model: str = Field(
        default="gemini/gemini-2.5-pro",
        description="LiteLLM provider/model identifier",
    )

    # User identity (optional flair for the briefing dialogue)
    user_name: str = Field(default="friend", description="First name used in dialogue")

    @field_validator("rss_feeds", mode="before")
    @classmethod
    def _parse_rss_feeds(cls, value: object) -> list[str]:
        """Accept JSON array, comma-separated, or list."""
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"RSS_FEEDS is not valid JSON: {exc}") from exc
                if not isinstance(parsed, list):
                    raise ValueError("RSS_FEEDS JSON must be a list")
                return [str(v).strip() for v in parsed if str(v).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        raise ValueError(f"Unsupported RSS_FEEDS type: {type(value).__name__}")

    @field_validator("output_dir", mode="after")
    @classmethod
    def _ensure_output_dir(cls, value: Path) -> Path:
        return value.expanduser().resolve()


def get_settings(**overrides: object) -> Settings:
    """Return a Settings instance, optionally with explicit overrides for tests."""
    return Settings(**overrides)  # type: ignore[arg-type]
