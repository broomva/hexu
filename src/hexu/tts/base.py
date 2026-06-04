"""TTS renderer protocol."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from hexu.dialogue.generator import DialogueScript


@runtime_checkable
class TTSRenderer(Protocol):
    """Render a dialogue script into a single audio file."""

    def render(
        self,
        script: DialogueScript,
        voice_a: str,
        voice_b: str,
        output_path: Path,
    ) -> Path:
        """Render the script to ``output_path`` and return the final path."""
        ...


def write_silence_wav(path: Path, duration_seconds: float = 1.0) -> Path:
    """Write a tiny silent WAV so renderers can no-op when their model
    isn't installed. Pure stdlib — works on every Python install."""
    import struct
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22_050
    n_frames = max(1, int(duration_seconds * sample_rate))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_frames, *[0] * n_frames))
    return path


__all__ = ["TTSRenderer", "write_silence_wav"]
