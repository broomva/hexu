"""OmniVoice Studio renderer — the self-owned, fully-local TTS keystone.

Unlike the sesame/kokoro stubs, this is a *functional* renderer. OmniVoice runs
a local FastAPI backend (default ``http://127.0.0.1:3900``) exposing a
``/generate`` endpoint. We POST one request per dialogue turn, decode the
returned WAV, and concatenate the turns into a single episode with a short gap
between speakers.

Why this matters: in a NotebookLM-style product the voice is both the
quality-determining layer *and* the layer most prone to vendor lock-in. Pointing
the clone at a local OmniVoice backend makes that layer self-owned, free at any
volume, and private — the configuration where the whole stack survives the
commercial churn that killed Huxe. See
``docs/specs/2026-06-03-huxe-alternative-blueprint.html``.

Request contract (derived from the OmniVoice MCP ``generate_speech`` tool):
    POST {base_url}/generate
    { "text", "language", "profile_id"?, "instruct"?, "speed", "steps" }
  → JSON including "audio_id", "audio_duration", and base64-encoded WAV data.

The exact JSON field carrying the base64 WAV is parsed tolerantly (several
candidate names) with a raw-audio-bytes fallback, because the field name is not
nailed down in the public MCP docstring. Confirm against a live backend via the
integration smoke in the README; the unit tests pin the documented shape.

Graceful degradation: if the backend is unreachable, raise a clear, actionable
RuntimeError by default — or, when ``HEXU_ALLOW_SILENT=1``, emit a silent
WAV so a CI/placeholder pipeline still produces a valid episode.
"""

from __future__ import annotations

import base64
import binascii
import io
import logging
import os
import wave
from pathlib import Path
from typing import Any

import httpx

from hexu.config import Settings
from hexu.dialogue.generator import DialogueScript, DialogueTurn
from hexu.tts.base import write_silence_wav

logger = logging.getLogger(__name__)

# Candidate JSON keys that may carry the base64-encoded WAV payload. The MCP
# docstring documents "base64-encoded WAV data" but not the field name; try the
# most likely names in priority order before falling back to raw bytes.
_AUDIO_B64_KEYS = (
    "audio_base64",
    "audio_b64",
    "audio",
    "wav_base64",
    "wav",
    "audio_data",
    "data",
)
# Candidate keys that may carry a filesystem path / URL to the generated audio.
_AUDIO_PATH_KEYS = ("audio_path", "output_path", "path", "file", "audio_url", "url")

_INTER_TURN_GAP_SECONDS = 0.35


def _allow_silent() -> bool:
    return os.environ.get("HEXU_ALLOW_SILENT", "0") == "1"


class OmniVoiceRenderer:
    """Render a dialogue script via a local OmniVoice Studio backend."""

    def __init__(self, *, config: Settings) -> None:
        self.config = config
        self.base_url = config.omnivoice_base_url.rstrip("/")
        self.steps = config.omnivoice_steps
        self.language = config.omnivoice_language
        self.speed = config.omnivoice_speed
        self.instruct = config.omnivoice_instruct

    # ---- request building -------------------------------------------------
    def _build_payload(self, turn: DialogueTurn, voice_a: str, voice_b: str) -> dict[str, Any]:
        profile_id = voice_a if turn.speaker == "HOST_A" else voice_b
        payload: dict[str, Any] = {
            "text": turn.text,
            "language": self.language,
            "speed": self.speed,
            "steps": self.steps,
        }
        # Empty profile_id → OmniVoice "voice design" mode (omit the field).
        if profile_id:
            payload["profile_id"] = profile_id
        # Optional style instruction (e.g. "narrator", "warm, measured").
        if self.instruct:
            payload["instruct"] = self.instruct
        return payload

    # ---- response parsing -------------------------------------------------
    @staticmethod
    def _extract_wav_bytes(response: httpx.Response) -> bytes:
        """Pull WAV bytes out of an OmniVoice /generate response.

        Handles three shapes: JSON with a base64 field, JSON with a path/URL,
        and a raw ``audio/*`` body.
        """
        content_type = response.headers.get("content-type", "")
        if content_type.startswith("audio/"):
            return response.content

        try:
            body = response.json()
        except ValueError:  # json.JSONDecodeError subclasses ValueError
            # Not JSON and not declared audio/* — assume the body *is* the audio.
            return response.content

        if not isinstance(body, dict):
            raise RuntimeError(f"OmniVoice returned non-object JSON: {type(body).__name__}")

        for key in _AUDIO_B64_KEYS:
            value = body.get(key)
            if isinstance(value, str) and value:
                try:
                    return base64.b64decode(value, validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise RuntimeError(
                        f"OmniVoice field '{key}' was not valid base64: {exc}"
                    ) from exc

        for key in _AUDIO_PATH_KEYS:
            value = body.get(key)
            if isinstance(value, str) and value and not value.startswith(("http://", "https://")):
                p = Path(value).expanduser()
                if p.is_file():
                    return p.read_bytes()

        raise RuntimeError(
            "OmniVoice response had no recognizable audio payload. "
            f"Keys present: {sorted(body)}. Expected one of {list(_AUDIO_B64_KEYS)} "
            "(base64 WAV) — confirm the backend contract and update _AUDIO_B64_KEYS."
        )

    # ---- main entry -------------------------------------------------------
    def render(
        self,
        script: DialogueScript,
        voice_a: str,
        voice_b: str,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if not script.turns:
            logger.warning("OmniVoice: empty script; writing silent placeholder")
            return write_silence_wav(output_path, 1.0)

        try:
            wav_chunks = self._synthesize_turns(script, voice_a, voice_b)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            # TimeoutException is the parent of Connect/Read/Write/PoolTimeout —
            # a cold-model-load read timeout is the most likely slow path, and it
            # is NOT a ConnectError, so it must be caught explicitly here.
            if _allow_silent():
                logger.warning(
                    "OmniVoice backend unreachable or too slow at %s (%s); "
                    "emitting silent WAV (HEXU_ALLOW_SILENT=1)",
                    self.base_url,
                    type(exc).__name__,
                )
                return write_silence_wav(output_path, script.estimated_duration_seconds)
            raise RuntimeError(
                f"OmniVoice backend unreachable or too slow at {self.base_url} "
                f"({type(exc).__name__}). Start it with "
                "`bash ~/.claude/skills/omnivoice/scripts/start-backend.sh` "
                "(health: GET /system/info); first synthesis can be slow while the "
                "model loads. Or set HEXU_ALLOW_SILENT=1 to emit a silent "
                "placeholder."
            ) from exc

        _concat_wavs(wav_chunks, output_path, gap_seconds=_INTER_TURN_GAP_SECONDS)
        return output_path

    def _synthesize_turns(
        self, script: DialogueScript, voice_a: str, voice_b: str
    ) -> list[bytes]:
        chunks: list[bytes] = []
        # TTS is slow (seconds per turn); a generous timeout avoids spurious
        # failures on longer turns or cold model load.
        with httpx.Client(base_url=self.base_url, timeout=httpx.Timeout(180.0)) as client:
            for idx, turn in enumerate(script.turns):
                payload = self._build_payload(turn, voice_a, voice_b)
                resp = client.post("/generate", json=payload)
                resp.raise_for_status()
                wav = self._extract_wav_bytes(resp)
                if not wav:
                    raise RuntimeError(f"OmniVoice returned empty audio for turn {idx}")
                chunks.append(wav)
        return chunks


def _concat_wavs(chunks: list[bytes], output_path: Path, gap_seconds: float = 0.35) -> Path:
    """Concatenate a list of in-memory WAV byte-strings into one WAV file.

    Uses the first chunk's frame parameters as canonical. A short silence gap is
    inserted between turns for natural pacing. Pure stdlib — no audio deps.
    """
    if not chunks:
        return write_silence_wav(output_path, 1.0)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Read the first chunk to establish canonical params.
    with wave.open(io.BytesIO(chunks[0]), "rb") as first:
        nchannels = first.getnchannels()
        sampwidth = first.getsampwidth()
        framerate = first.getframerate()
        frames = [first.readframes(first.getnframes())]

    gap_frames = b"\x00" * int(gap_seconds * framerate) * nchannels * sampwidth

    for chunk in chunks[1:]:
        with wave.open(io.BytesIO(chunk), "rb") as w:
            got = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            if got != (nchannels, sampwidth, framerate):
                # Appending mismatched frames would emit audibly corrupt audio
                # (wrong rate/width). Fail loud rather than ship garbage — a
                # single consistent backend should never hit this.
                raise RuntimeError(
                    "OmniVoice returned inconsistent WAV params across turns: "
                    f"expected (ch,width,rate)={(nchannels, sampwidth, framerate)}, "
                    f"got {got}. Cannot concatenate without resampling."
                )
            frames.append(gap_frames)
            frames.append(w.readframes(w.getnframes()))

    with wave.open(str(output_path), "wb") as out:
        out.setnchannels(nchannels)
        out.setsampwidth(sampwidth)
        out.setframerate(framerate)
        out.writeframes(b"".join(frames))
    return output_path


__all__ = ["OmniVoiceRenderer"]
