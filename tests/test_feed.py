"""Tests for the RSS feed publisher + storage backends."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import pytest

from hexu.config import get_settings
from hexu.feed.publisher import Episode, FeedPublisher
from hexu.feed.storage import LocalStorage


def _make_episode(audio_path: Path, episode_id: str = "20260522-060000") -> Episode:
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    audio_path.write_bytes(b"RIFF0000WAVEfmt ")  # fake but non-empty
    return Episode(
        id=episode_id,
        title=f"Daily Briefing — {episode_id}",
        description="Test episode.",
        audio_url=f"http://localhost:8080/audio/{audio_path.name}",
        audio_path=audio_path,
        duration_seconds=420,
        published_at=datetime(2026, 5, 22, 6, 0, tzinfo=timezone.utc),
    )


def test_feed_publisher_appends_and_writes_valid_rss(tmp_path: Path):
    config = get_settings(output_dir=tmp_path)
    publisher = FeedPublisher(config)

    audio = tmp_path / "audio" / "briefing-1.wav"
    episode = _make_episode(audio)
    publisher.append(episode)

    assert publisher.manifest_path.exists()
    manifest = json.loads(publisher.manifest_path.read_text(encoding="utf-8"))
    assert len(manifest) == 1
    assert manifest[0]["id"] == episode.id

    assert publisher.feed_path.exists()
    xml = ET.parse(publisher.feed_path)
    root = xml.getroot()
    # Either feedgen-style rss/channel or the minimal fallback — both must be valid XML
    assert root.tag.endswith("rss")
    channel = root.find("channel")
    assert channel is not None
    titles = [el.text for el in channel.findall("item/title")]
    assert any("20260522" in (t or "") for t in titles)


def test_feed_publisher_dedupes_by_id(tmp_path: Path):
    config = get_settings(output_dir=tmp_path)
    publisher = FeedPublisher(config)

    audio = tmp_path / "audio" / "briefing-1.wav"
    first = _make_episode(audio)
    publisher.append(first)
    publisher.append(first)

    manifest = json.loads(publisher.manifest_path.read_text(encoding="utf-8"))
    assert len(manifest) == 1


def test_local_storage_copies_audio_and_builds_url(tmp_path: Path):
    config = get_settings(
        output_dir=tmp_path, feed_base_url="http://localhost:8080/"
    )
    storage = LocalStorage(config)
    src = tmp_path / "external" / "briefing.wav"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(b"audio")
    url = storage.put_audio(src, "audio/briefing.wav")
    assert url == "http://localhost:8080/audio/briefing.wav"
    assert (tmp_path / "audio" / "briefing.wav").exists()
