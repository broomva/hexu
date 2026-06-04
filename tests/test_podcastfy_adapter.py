"""Tests for the Podcastfy adapter — config-driven TTS model selection.

Bring-up (BRO-1386) surfaced that the adapter hardcoded `tts_model="openai"`,
which 429s without OpenAI billing. The fix makes it config-driven, defaulting to
the free keyless `edge` backend. These tests pin the default and verify the
configured model is actually forwarded to podcastfy.
"""

from __future__ import annotations

import sys
import types
import wave
from pathlib import Path

from hexu.config import get_settings
from hexu.dialogue.generator import DialogueScript, DialogueTurn
from hexu.tts.podcastfy_adapter import PodcastfyRenderer


def _script() -> DialogueScript:
    return DialogueScript(
        turns=[
            DialogueTurn(speaker="HOST_A", text="Morning."),
            DialogueTurn(speaker="HOST_B", text="Morning to you too."),
        ],
        estimated_duration_seconds=12,
    )


def test_default_tts_model_is_edge():
    # Edge is free + keyless — the correct out-of-the-box default.
    assert get_settings().podcastfy_tts_model == "edge"


def test_default_voices_are_edge_valid():
    """Guard: the default TTS model is edge, so the default voice names must be
    edge-tts voices (…Neural). edge-tts validates names client-side and raises
    ValueError before any network call — a Google 'Journey' default here would
    make the zero-config quickstart crash. This is the test that would have
    caught the model-default/voice-default desync (BRO-1386 P20)."""
    cfg = get_settings()
    assert cfg.voice_host_a.endswith("Neural"), cfg.voice_host_a
    assert cfg.voice_host_b.endswith("Neural"), cfg.voice_host_b


def test_render_forwards_configured_tts_model(monkeypatch, tmp_path):
    """The adapter must pass config.podcastfy_tts_model to generate_podcast,
    not a hardcoded value."""
    seen: dict[str, object] = {}

    def fake_generate_podcast(*, transcript_file, tts_model, conversation_config, **_):
        seen["tts_model"] = tts_model
        seen["voices"] = conversation_config["text_to_speech"]["default_voices"]
        # Return a real tiny WAV path so the adapter's copy step works.
        out = tmp_path / "podcastfy_out.wav"
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22_050)
            w.writeframes(b"\x00\x00" * 2205)
        return str(out)

    # Inject a fake podcastfy.client module so the in-function import resolves.
    fake_client = types.ModuleType("podcastfy.client")
    fake_client.generate_podcast = fake_generate_podcast  # type: ignore[attr-defined]
    fake_pkg = types.ModuleType("podcastfy")
    monkeypatch.setitem(sys.modules, "podcastfy", fake_pkg)
    monkeypatch.setitem(sys.modules, "podcastfy.client", fake_client)

    cfg = get_settings(podcastfy_tts_model="edge")
    out = PodcastfyRenderer(config=cfg).render(
        _script(), "en-US-AndrewNeural", "en-US-AvaNeural", tmp_path / "ep.wav"
    )
    assert out.exists()
    assert seen["tts_model"] == "edge"
    assert seen["voices"] == {"question": "en-US-AndrewNeural", "answer": "en-US-AvaNeural"}


def test_transitive_dep_import_error_message(monkeypatch, tmp_path):
    """A missing transitive dep (e.g. playwright) must NOT be mislabeled
    'podcastfy not installed'."""
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "podcastfy.client" or name.startswith("podcastfy.client"):
            raise ImportError("No module named 'playwright'", name="playwright")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.delenv("HEXU_ALLOW_SILENT", raising=False)

    cfg = get_settings()
    try:
        PodcastfyRenderer(config=cfg).render(_script(), "a", "b", tmp_path / "ep.wav")
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        msg = str(exc)
        assert "playwright" in msg
        assert "podcastfy not installed" not in msg
