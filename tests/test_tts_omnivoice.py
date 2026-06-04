"""Tests for the OmniVoice TTS renderer.

The backend is mocked with httpx's native MockTransport (no extra dep): we patch
the renderer's ``httpx.Client`` constructor to inject a transport whose handler
records requests and returns canned WAV responses. This lets us assert the
request shape (per-turn POST, voice mapping, payload fields), the base64 → WAV
concatenation, the response-field tolerance, and the error / silent-fallback
paths — all without a live OmniVoice backend.
"""

from __future__ import annotations

import base64
import io
import wave
from pathlib import Path

import httpx
import pytest

from hexu.config import get_settings
from hexu.dialogue.generator import DialogueScript, DialogueTurn
from hexu.tts.omnivoice import OmniVoiceRenderer

# Capture the genuine client BEFORE any monkeypatch — patching
# `hexu.tts.omnivoice.httpx.Client` mutates the shared httpx module, so a
# naive factory that calls httpx.Client() would recurse into itself.
_REAL_HTTPX_CLIENT = httpx.Client


# ---- helpers --------------------------------------------------------------
def _wav_bytes(duration: float = 0.2, framerate: int = 22_050) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(framerate)
        n = int(duration * framerate)
        w.writeframes(b"\x00\x00" * n)
    return buf.getvalue()


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def _script() -> DialogueScript:
    return DialogueScript(
        turns=[
            DialogueTurn(speaker="HOST_A", text="Good morning. Big day on the calendar."),
            DialogueTurn(speaker="HOST_B", text="It is. Three meetings and a deadline."),
            DialogueTurn(speaker="HOST_A", text="Let's start with the inbox highlights."),
        ],
        estimated_duration_seconds=30,
    )


def _patch_client(monkeypatch, handler) -> list[httpx.Request]:
    """Patch the renderer's httpx.Client to route through a MockTransport.

    Returns a list that will be populated with every request seen.
    """
    seen: list[httpx.Request] = []

    def recording_handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    def make_client(*_args, **kwargs):
        return _REAL_HTTPX_CLIENT(
            base_url=kwargs.get("base_url", ""),
            transport=httpx.MockTransport(recording_handler),
        )

    monkeypatch.setattr("hexu.tts.omnivoice.httpx.Client", make_client)
    return seen


def _renderer(**overrides) -> OmniVoiceRenderer:
    cfg = get_settings(tts_provider="omnivoice", **overrides)
    return OmniVoiceRenderer(config=cfg)


# ---- tests ----------------------------------------------------------------
def test_posts_once_per_turn(monkeypatch, tmp_path):
    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes()).decode()}))
    out = _renderer().render(_script(), "voiceA", "voiceB", tmp_path / "ep.wav")
    assert out.exists()
    assert len(seen) == 3
    assert all(r.url.path == "/generate" and r.method == "POST" for r in seen)


def test_voice_mapping_per_speaker(monkeypatch, tmp_path):
    import json as _json

    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes()).decode()}))
    _renderer().render(_script(), "voiceA", "voiceB", tmp_path / "ep.wav")
    profiles = [_json.loads(r.content)["profile_id"] for r in seen]
    # script alternates A, B, A
    assert profiles == ["voiceA", "voiceB", "voiceA"]


def test_payload_carries_config_fields(monkeypatch, tmp_path):
    import json as _json

    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes()).decode()}))
    _renderer(omnivoice_steps=8, omnivoice_language="es", omnivoice_speed=1.25).render(
        _script(), "a", "b", tmp_path / "ep.wav"
    )
    body = _json.loads(seen[0].content)
    assert body["steps"] == 8
    assert body["language"] == "es"
    assert body["speed"] == 1.25
    assert body["text"]


def test_empty_profile_omits_field(monkeypatch, tmp_path):
    import json as _json

    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes()).decode()}))
    _renderer().render(_script(), "", "", tmp_path / "ep.wav")  # voice-design mode
    assert all("profile_id" not in _json.loads(r.content) for r in seen)


def test_concatenation_sums_turns(monkeypatch, tmp_path):
    # each turn returns 0.2s of audio; 3 turns + 2 inter-turn gaps (0.35s)
    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes(0.2)).decode()}))
    out = _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    dur = _wav_duration(out)
    # 3*0.2 + 2*0.35 = 1.3s (allow tolerance for integer-frame rounding)
    assert 1.2 < dur < 1.4


@pytest.mark.parametrize("key", ["audio_base64", "audio", "data", "wav_base64"])
def test_response_field_variants(monkeypatch, tmp_path, key):
    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={key: base64.b64encode(_wav_bytes()).decode()}))
    out = _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    assert out.exists() and _wav_duration(out) > 0


def test_raw_audio_bytes_response(monkeypatch, tmp_path):
    _patch_client(monkeypatch, lambda req: httpx.Response(200, content=_wav_bytes(), headers={"content-type": "audio/wav"}))
    out = _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    assert out.exists() and _wav_duration(out) > 0


def test_unrecognized_payload_raises(monkeypatch, tmp_path):
    _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"unexpected": "shape", "audio_id": "x"}))
    with pytest.raises(RuntimeError, match="no recognizable audio payload"):
        _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")


def test_connect_error_raises_actionable(monkeypatch, tmp_path):
    def boom(req):
        raise httpx.ConnectError("connection refused")

    _patch_client(monkeypatch, boom)
    monkeypatch.delenv("HEXU_ALLOW_SILENT", raising=False)
    with pytest.raises(RuntimeError, match="OmniVoice backend unreachable"):
        _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")


def test_connect_error_silent_fallback(monkeypatch, tmp_path):
    def boom(req):
        raise httpx.ConnectError("connection refused")

    _patch_client(monkeypatch, boom)
    monkeypatch.setenv("HEXU_ALLOW_SILENT", "1")
    out = _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    assert out.exists()  # silent placeholder written instead of raising


def test_read_timeout_raises_actionable(monkeypatch, tmp_path):
    # A cold-model-load read timeout is NOT a ConnectError; it must still be
    # caught (TimeoutException is the parent of all four timeout types).
    def slow(req):
        raise httpx.ReadTimeout("model load exceeded timeout")

    _patch_client(monkeypatch, slow)
    monkeypatch.delenv("HEXU_ALLOW_SILENT", raising=False)
    with pytest.raises(RuntimeError, match="unreachable or too slow"):
        _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")


def test_read_timeout_silent_fallback(monkeypatch, tmp_path):
    def slow(req):
        raise httpx.ReadTimeout("model load exceeded timeout")

    _patch_client(monkeypatch, slow)
    monkeypatch.setenv("HEXU_ALLOW_SILENT", "1")
    out = _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    assert out.exists()


def test_instruct_sent_when_configured(monkeypatch, tmp_path):
    import json as _json

    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes()).decode()}))
    _renderer(omnivoice_instruct="narrator").render(_script(), "a", "b", tmp_path / "ep.wav")
    assert all(_json.loads(r.content)["instruct"] == "narrator" for r in seen)


def test_instruct_omitted_when_empty(monkeypatch, tmp_path):
    import json as _json

    seen = _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes()).decode()}))
    _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    assert all("instruct" not in _json.loads(r.content) for r in seen)


def test_path_fallback_reads_file(monkeypatch, tmp_path):
    # Response carries a filesystem path instead of inline base64.
    wav_file = tmp_path / "from_backend.wav"
    wav_file.write_bytes(_wav_bytes())
    _patch_client(
        monkeypatch,
        lambda req: httpx.Response(200, json={"audio_id": "x", "audio_path": str(wav_file)}),
    )
    out = _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")
    assert out.exists() and _wav_duration(out) > 0


def test_param_mismatch_raises(monkeypatch, tmp_path):
    # First turn 22050Hz, second turn 16000Hz → cannot concat → raise loud.
    calls = {"n": 0}

    def varying(req):
        calls["n"] += 1
        rate = 22_050 if calls["n"] == 1 else 16_000
        return httpx.Response(200, json={"audio_base64": base64.b64encode(_wav_bytes(framerate=rate)).decode()})

    _patch_client(monkeypatch, varying)
    with pytest.raises(RuntimeError, match="inconsistent WAV params"):
        _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")


def test_empty_script_writes_silence(monkeypatch, tmp_path):
    _patch_client(monkeypatch, lambda req: httpx.Response(200, json={"audio_base64": ""}))
    # The validator forbids empty turns; model_construct bypasses it to exercise
    # the renderer's defensive empty-script branch.
    empty = DialogueScript.model_construct(turns=[], estimated_duration_seconds=1)
    out = _renderer().render(empty, "a", "b", tmp_path / "ep.wav")
    assert out.exists()


def test_http_error_propagates(monkeypatch, tmp_path):
    _patch_client(monkeypatch, lambda req: httpx.Response(500, json={"error": "model oom"}))
    with pytest.raises(httpx.HTTPStatusError):
        _renderer().render(_script(), "a", "b", tmp_path / "ep.wav")


def test_registry_builds_omnivoice(monkeypatch):
    from hexu.tts import build_renderer

    r = build_renderer(get_settings(tts_provider="omnivoice"))
    assert isinstance(r, OmniVoiceRenderer)
