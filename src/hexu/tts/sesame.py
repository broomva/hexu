"""Sesame CSM renderer (optional GPU dep).

Primary target for production: closest open-weight model to NotebookLM voice
quality. Heavy dep — only loaded when actually invoked.

By default, raises `RuntimeError` if torch is missing (loud failure — caller
chooses fallback explicitly). Set `HEXU_ALLOW_SILENT=1` in env to
opt into silent-WAV degradation (testing / CI / placeholder-pipeline only).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from hexu.dialogue.generator import DialogueScript
from hexu.tts.base import write_silence_wav

logger = logging.getLogger(__name__)


def _allow_silent() -> bool:
    return os.environ.get("HEXU_ALLOW_SILENT", "0") == "1"


class SesameRenderer:
    """Sesame CSM (Conversational Speech Model) renderer."""

    def __init__(self) -> None:
        self._model: Any | None = None

    @property
    def model(self) -> Any:
        if self._model is None:
            try:
                # TODO: integrate Sesame CSM model
                # Reference: https://github.com/SesameAILabs/csm
                # Expected import (subject to change as the OSS release lands):
                #   from csm import CSM
                #   self._model = CSM.from_pretrained("sesame/csm-1b")
                import torch  # noqa: F401  # type: ignore[import-not-found]
            except ImportError as exc:  # pragma: no cover - exercised at runtime
                raise RuntimeError(
                    "Sesame CSM requires `torch` and `torchaudio`. "
                    "Install with `uv pip install -e '.[sesame]'` (GPU recommended). "
                    "To allow silent-WAV degradation for testing, set "
                    "HEXU_ALLOW_SILENT=1."
                ) from exc
            self._model = object()  # placeholder until the model lands
        return self._model

    def render(
        self,
        script: DialogueScript,
        voice_a: str,
        voice_b: str,
        output_path: Path,
    ) -> Path:
        """Render dialogue to a single audio file.

        Until Sesame CSM is wired in, this writes a silent WAV proportional
        to the estimated duration when `HEXU_ALLOW_SILENT=1`. Otherwise
        raises RuntimeError loudly so the caller is forced to choose another
        renderer or install the deps.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _ = self.model  # noqa: F841 — triggers the heavy import
            # TODO: integrate Sesame CSM model
            # for turn in script.turns:
            #     voice = voice_a if turn.speaker == "HOST_A" else voice_b
            #     audio = self.model.generate(text=turn.text, speaker=voice)
            #     ...concatenate...
            if _allow_silent():
                logger.warning(
                    "Sesame model not yet integrated; emitting silent WAV "
                    "(HEXU_ALLOW_SILENT=1)"
                )
            return write_silence_wav(output_path, script.estimated_duration_seconds)
        except RuntimeError:
            if _allow_silent():
                logger.warning(
                    "Sesame CSM deps missing; emitting silent WAV "
                    "(HEXU_ALLOW_SILENT=1)"
                )
                return write_silence_wav(
                    output_path, script.estimated_duration_seconds
                )
            raise


__all__ = ["SesameRenderer"]
