"""Podcastfy adapter — default path that works out of the box.

Podcastfy ships its own LLM + TTS pipeline. We use it as the default renderer
because it handles voice routing and provider abstractions, so the user
doesn't need to set up GPU model weights to ship their first episode.

By default, raises on missing podcastfy or runtime failure (loud failure).
Set `HEXU_ALLOW_SILENT=1` to opt into silent-WAV degradation (testing
/ CI / placeholder-pipeline only).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from hexu.config import Settings
from hexu.dialogue.generator import DialogueScript
from hexu.tts.base import write_silence_wav

logger = logging.getLogger(__name__)


def _allow_silent() -> bool:
    return os.environ.get("HEXU_ALLOW_SILENT", "0") == "1"


class PodcastfyRenderer:
    """Bridge a pre-built dialogue script into Podcastfy's TTS layer."""

    def __init__(self, *, config: Settings) -> None:
        self.config = config
        self._client: Any | None = None

    def _script_to_transcript(self, script: DialogueScript) -> str:
        """Serialize the script into Podcastfy's expected `<Person1>` / `<Person2>` form."""
        lines: list[str] = []
        for turn in script.turns:
            tag = "Person1" if turn.speaker == "HOST_A" else "Person2"
            lines.append(f"<{tag}>{turn.text}</{tag}>")
        return "\n".join(lines)

    def render(
        self,
        script: DialogueScript,
        voice_a: str,
        voice_b: str,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            from podcastfy.client import generate_podcast  # type: ignore[import-not-found]
        except ImportError as exc:
            # Distinguish "podcastfy itself missing" from "podcastfy installed but
            # a transitive dep (e.g. playwright, edge_tts) is not" — the latter is
            # the common real-world failure and the old message mislabeled it.
            missing = (getattr(exc, "name", "") or "").split(".")[0]
            if missing and missing != "podcastfy":
                detail = (
                    f"podcastfy is installed but its dependency '{missing}' is not. "
                    f"Install it: `uv add {missing}`."
                )
            else:
                detail = "podcastfy not installed. `uv add podcastfy`."
            if _allow_silent():
                logger.warning("%s Emitting silent WAV (HEXU_ALLOW_SILENT=1)", detail)
                return write_silence_wav(
                    output_path, script.estimated_duration_seconds
                )
            raise RuntimeError(
                f"{detail} Or set HEXU_ALLOW_SILENT=1 to emit a silent placeholder."
            ) from exc

        transcript = self._script_to_transcript(script)
        try:
            # Podcastfy's API takes a transcript file path; write a temp file.
            transcript_path = output_path.with_suffix(".transcript.txt")
            transcript_path.write_text(transcript, encoding="utf-8")
            audio_path = generate_podcast(
                transcript_file=str(transcript_path),
                # edge = free, keyless (default); openai/elevenlabs need keys+billing.
                tts_model=self.config.podcastfy_tts_model,
                conversation_config={
                    "text_to_speech": {
                        "default_voices": {
                            "question": voice_a,
                            "answer": voice_b,
                        }
                    }
                },
            )
            # Move/copy podcastfy's output to our expected location.
            audio_path = Path(audio_path)
            if audio_path != output_path:
                output_path.write_bytes(audio_path.read_bytes())
            return output_path
        except Exception as exc:
            if _allow_silent():
                logger.warning(
                    "podcastfy render failed (%s); emitting silent WAV "
                    "(HEXU_ALLOW_SILENT=1)",
                    exc,
                )
                return write_silence_wav(
                    output_path, script.estimated_duration_seconds
                )
            raise


__all__ = ["PodcastfyRenderer"]
