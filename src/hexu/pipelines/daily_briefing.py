"""Daily briefing pipeline: sources → script → audio → publish."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel
from rich.console import Console

from hexu.config import Settings
from hexu.dialogue.generator import (
    BriefingContext,
    DialogueScript,
    generate_briefing_script,
)
from hexu.feed.publisher import Episode, FeedPublisher
from hexu.feed.storage import build_storage
from hexu.fetchers import fetch_calendar, fetch_gmail, fetch_rss
from hexu.tts import build_renderer


class EpisodeResult(BaseModel):
    """Result of a single briefing run."""

    episode_id: str
    audio_path: Path
    audio_url: str
    feed_path: Path
    feed_url: str
    duration_seconds: int
    script_turns: int


def run_daily_briefing(
    config: Settings,
    *,
    console: Console | None = None,
    skip_sources: bool = False,
) -> EpisodeResult:
    """End-to-end daily briefing.

    Parameters
    ----------
    config:
        Application settings.
    console:
        Optional rich Console (for tests / piping).
    skip_sources:
        When True, skip the network fetchers and produce a content-free
        episode (smoke-test path used by ``hexu status`` etc).
    """
    console = console or Console()
    now = datetime.now(tz=timezone.utc)

    console.log("[bold cyan]hexu[/] daily briefing starting")

    if skip_sources:
        emails: list = []
        events: list = []
        articles: list = []
    else:
        console.log("Fetching Gmail summaries...")
        emails = fetch_gmail(config)
        console.log(f"  → {len(emails)} emails")

        console.log("Fetching calendar events...")
        events = fetch_calendar(config)
        console.log(f"  → {len(events)} events")

        console.log("Fetching RSS articles...")
        articles = fetch_rss(config)
        console.log(f"  → {len(articles)} articles")

    context = BriefingContext(
        user_name=config.user_name,
        emails=emails,
        events=events,
        articles=articles,
        generated_at=now,
    )

    console.log("Generating dialogue script via LLM...")
    script: DialogueScript = generate_briefing_script(context, config)
    console.log(f"  → {len(script.turns)} turns, ~{script.estimated_duration_seconds}s")

    episode_id = now.strftime("%Y%m%d-%H%M%S")
    audio_filename = f"briefing-{episode_id}.wav"
    audio_path = config.output_dir / "audio" / audio_filename
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    console.log(f"Rendering audio via {config.tts_provider}...")
    renderer = build_renderer(config)
    audio_path = renderer.render(
        script,
        voice_a=config.voice_host_a,
        voice_b=config.voice_host_b,
        output_path=audio_path,
    )

    console.log("Publishing audio + feed...")
    storage = build_storage(config)
    audio_url = storage.put_audio(audio_path, f"audio/{audio_filename}")

    publisher = FeedPublisher(config)
    episode = Episode(
        id=episode_id,
        title=f"Daily Briefing — {now.strftime('%Y-%m-%d')}",
        description=(
            f"Daily AI-generated briefing covering {len(emails)} emails, "
            f"{len(events)} calendar events, and {len(articles)} news articles."
        ),
        audio_url=audio_url,
        audio_path=audio_path,
        duration_seconds=script.estimated_duration_seconds,
        published_at=now,
    )
    publisher.append(episode)
    feed_url = storage.put_feed(publisher.feed_path, "feed.xml")

    console.log(f"[bold green]Done[/] — feed at {feed_url}")
    return EpisodeResult(
        episode_id=episode_id,
        audio_path=audio_path,
        audio_url=audio_url,
        feed_path=publisher.feed_path,
        feed_url=feed_url,
        duration_seconds=script.estimated_duration_seconds,
        script_turns=len(script.turns),
    )


__all__ = ["EpisodeResult", "run_daily_briefing"]
