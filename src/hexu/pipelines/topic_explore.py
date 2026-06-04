"""Ad-hoc topic exploration pipeline."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from rich.console import Console

from hexu.config import Settings
from hexu.dialogue.generator import DialogueScript, generate_topic_script
from hexu.feed.publisher import Episode, FeedPublisher
from hexu.feed.storage import build_storage
from hexu.pipelines.daily_briefing import EpisodeResult
from hexu.tts import build_renderer


def _slugify(text: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")
    return cleaned[:max_len] or "topic"


def run_topic_exploration(
    topic: str,
    config: Settings,
    *,
    console: Console | None = None,
) -> EpisodeResult:
    """Generate an 8–12 minute topic-exploration episode."""
    console = console or Console()
    now = datetime.now(tz=timezone.utc)
    console.log(f"[bold cyan]hexu[/] topic exploration: {topic!r}")

    script: DialogueScript = generate_topic_script(topic, config)
    console.log(f"  → {len(script.turns)} turns, ~{script.estimated_duration_seconds}s")

    slug = _slugify(topic)
    episode_id = f"{now.strftime('%Y%m%d-%H%M%S')}-{slug}"
    audio_filename = f"topic-{episode_id}.wav"
    audio_path = config.output_dir / "audio" / audio_filename
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    renderer = build_renderer(config)
    audio_path = renderer.render(
        script,
        voice_a=config.voice_host_a,
        voice_b=config.voice_host_b,
        output_path=audio_path,
    )

    storage = build_storage(config)
    audio_url = storage.put_audio(audio_path, f"audio/{audio_filename}")
    publisher = FeedPublisher(config)
    episode = Episode(
        id=episode_id,
        title=f"Topic — {topic}",
        description=f"On-demand topic exploration: {topic}",
        audio_url=audio_url,
        audio_path=audio_path,
        duration_seconds=script.estimated_duration_seconds,
        published_at=now,
    )
    publisher.append(episode)
    feed_url = storage.put_feed(publisher.feed_path, "feed.xml")

    return EpisodeResult(
        episode_id=episode_id,
        audio_path=audio_path,
        audio_url=audio_url,
        feed_path=publisher.feed_path,
        feed_url=feed_url,
        duration_seconds=script.estimated_duration_seconds,
        script_turns=len(script.turns),
    )


__all__ = ["run_topic_exploration"]
