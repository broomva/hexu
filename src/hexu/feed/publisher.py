"""RSS publisher — produces an iTunes-compatible feed via feedgen."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from hexu.config import Settings


class Episode(BaseModel):
    """A single published episode."""

    id: str
    title: str
    description: str
    audio_url: str
    audio_path: Path
    duration_seconds: int
    published_at: datetime = Field(default_factory=lambda: datetime.now(tz=timezone.utc))
    explicit: bool = False


class FeedPublisher:
    """Reads/writes an episodes manifest, then renders RSS via feedgen."""

    def __init__(self, config: Settings) -> None:
        self.config = config
        self.output_dir = config.output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.output_dir / "episodes.json"
        self.feed_path = self.output_dir / "feed.xml"

    def _load_manifest(self) -> list[Episode]:
        if not self.manifest_path.exists():
            return []
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return [Episode.model_validate(item) for item in raw]

    def _save_manifest(self, episodes: list[Episode]) -> None:
        serialized = [json.loads(e.model_dump_json()) for e in episodes]
        self.manifest_path.write_text(
            json.dumps(serialized, indent=2, sort_keys=True), encoding="utf-8"
        )

    def append(self, episode: Episode) -> list[Episode]:
        """Append an episode to the manifest and rewrite the RSS feed."""
        episodes = self._load_manifest()
        # Dedup by id (replace if existing).
        episodes = [e for e in episodes if e.id != episode.id]
        episodes.append(episode)
        episodes.sort(key=lambda e: e.published_at, reverse=True)
        self._save_manifest(episodes)
        self._render_feed(episodes)
        return episodes

    def _render_feed(self, episodes: list[Episode]) -> None:
        try:
            from feedgen.feed import FeedGenerator  # type: ignore[import-not-found]
        except ImportError:
            # feedgen not installed — write a minimal RSS shell instead.
            self.feed_path.write_text(
                _minimal_rss(self.config, episodes), encoding="utf-8"
            )
            return

        fg: Any = FeedGenerator()
        fg.load_extension("podcast")
        fg.title("hexu — Daily Briefing")
        fg.description("Your daily AI-generated podcast briefing.")
        fg.link(href=self.config.feed_base_url, rel="alternate")
        fg.link(href=f"{self.config.feed_base_url}feed.xml", rel="self")
        fg.language("en")
        fg.podcast.itunes_category("Technology")
        fg.podcast.itunes_explicit("no")
        fg.podcast.itunes_author("hexu")
        fg.podcast.itunes_summary("Self-hosted daily AI podcast briefing.")

        for episode in episodes:
            fe: Any = fg.add_entry()
            fe.id(episode.id)
            fe.title(episode.title)
            fe.description(episode.description)
            fe.published(episode.published_at)
            fe.enclosure(
                url=episode.audio_url,
                length=str(episode.audio_path.stat().st_size if episode.audio_path.exists() else 0),
                type="audio/mpeg" if episode.audio_url.endswith(".mp3") else "audio/wav",
            )
            fe.podcast.itunes_duration(_format_duration(episode.duration_seconds))
            fe.podcast.itunes_explicit("yes" if episode.explicit else "no")

        fg.rss_file(str(self.feed_path), pretty=True)


def _format_duration(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, sec = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{sec:02d}"
    return f"{minutes:02d}:{sec:02d}"


def _minimal_rss(config: Settings, episodes: list[Episode]) -> str:
    """Tiny RSS 2.0 fallback when feedgen isn't available — just enough for tests."""
    items: list[str] = []
    for episode in episodes:
        items.append(
            "<item>\n"
            f"  <title>{episode.title}</title>\n"
            f"  <guid>{episode.id}</guid>\n"
            f"  <description>{episode.description}</description>\n"
            f"  <pubDate>{episode.published_at.strftime('%a, %d %b %Y %H:%M:%S %z')}</pubDate>\n"
            f"  <enclosure url=\"{episode.audio_url}\" type=\"audio/mpeg\" length=\"0\"/>\n"
            "</item>"
        )
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<rss version=\"2.0\" xmlns:itunes=\"http://www.itunes.com/dtds/podcast-1.0.dtd\">\n"
        "<channel>\n"
        "  <title>hexu — Daily Briefing</title>\n"
        f"  <link>{config.feed_base_url}</link>\n"
        "  <description>Self-hosted daily AI podcast briefing.</description>\n"
        "  <language>en</language>\n"
        + "\n".join(items)
        + "\n</channel>\n</rss>\n"
    )


__all__ = ["Episode", "FeedPublisher"]
