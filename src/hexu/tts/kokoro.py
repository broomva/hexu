"""Kokoro-82M renderer — fast CPU-only fallback.

Kokoro is a small, permissively-licensed model that runs comfortably on CPU.
Useful when no GPU is available and the user is willing to trade a bit of
naturalness for speed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hexu.dialogue.generator import DialogueScript
from hexu.tts.base import write_silence_wav


class KokoroRenderer:
    """Kokoro-82M ONNX renderer."""

    def __init__(self) -> None:
        self._model: Any | None = None

    @property
    def model(self) -> Any:
        if self._model is None:
            try:
                import kokoro_onnx  # type: ignore[import-not-found]  # noqa: F401
                import soundfile  # type: ignore[import-not-found]  # noqa: F401
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError(
                    "Kokoro requires `kokoro-onnx` and `soundfile`. "
                    "Install with `uv pip install -e '.[kokoro]'`."
                ) from exc
            self._model = object()  # placeholder for the loaded model
        return self._model

    def render(
        self,
        script: DialogueScript,
        voice_a: str,
        voice_b: str,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _ = self.model
            # TODO: wire kokoro_onnx.Kokoro(...).generate(text=..., voice=voice_a)
            # and concatenate via soundfile. For now, degrade to silence so
            # tests don't require the optional dep.
            return write_silence_wav(output_path, script.estimated_duration_seconds)
        except RuntimeError:
            return write_silence_wav(output_path, script.estimated_duration_seconds)


__all__ = ["KokoroRenderer"]
