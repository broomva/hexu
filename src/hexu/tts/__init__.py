"""TTS renderer registry."""

from hexu.config import Settings
from hexu.tts.base import TTSRenderer
from hexu.tts.kokoro import KokoroRenderer
from hexu.tts.omnivoice import OmniVoiceRenderer
from hexu.tts.podcastfy_adapter import PodcastfyRenderer
from hexu.tts.sesame import SesameRenderer


def build_renderer(config: Settings) -> TTSRenderer:
    """Return the configured renderer instance."""
    if config.tts_provider == "omnivoice":
        return OmniVoiceRenderer(config=config)
    if config.tts_provider == "sesame":
        return SesameRenderer()
    if config.tts_provider == "kokoro":
        return KokoroRenderer()
    return PodcastfyRenderer(config=config)


__all__ = [
    "KokoroRenderer",
    "OmniVoiceRenderer",
    "PodcastfyRenderer",
    "SesameRenderer",
    "TTSRenderer",
    "build_renderer",
]
