"""RSS fetcher — pulls headlines/summaries from configured feeds via feedparser."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from pydantic import BaseModel, Field

from hexu.config import Settings


class RssArticle(BaseModel):
    """A single article from an RSS/Atom feed."""

    feed_title: str
    title: str
    summary: str = Field(default="")
    published: datetime
    url: str


def _parse_published(entry: Any) -> datetime:
    """Best-effort parsing of an entry's publication time."""
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if parsed is not None:
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
    raw = getattr(entry, "published", None) or getattr(entry, "updated", None)
    if raw:
        try:
            return parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            pass
    return datetime.now(tz=timezone.utc)


def _entry_to_article(feed_title: str, entry: Any) -> RssArticle:
    summary = (
        getattr(entry, "summary", None)
        or getattr(entry, "description", None)
        or ""
    )
    return RssArticle(
        feed_title=feed_title,
        title=getattr(entry, "title", "(no title)"),
        summary=summary,
        published=_parse_published(entry),
        url=getattr(entry, "link", ""),
    )


def fetch(
    config: Settings,
    *,
    parser: Any | None = None,
    feeds: list[str] | None = None,
) -> list[RssArticle]:
    """Fetch articles from all configured feeds, deduplicated by URL.

    Parameters
    ----------
    config:
        Application settings (used for ``rss_feeds`` when ``feeds`` is None).
    parser:
        Optional ``feedparser`` substitute for tests.
    feeds:
        Optional explicit feed list (overrides config).
    """
    if parser is None:
        import feedparser  # type: ignore[import-not-found]

        parser = feedparser

    feed_urls = feeds if feeds is not None else config.rss_feeds
    articles: list[RssArticle] = []
    seen: set[str] = set()

    for url in feed_urls:
        if not url.strip():
            continue
        parsed = parser.parse(url)
        feed_title = getattr(getattr(parsed, "feed", None), "title", url) or url
        for entry in getattr(parsed, "entries", []) or []:
            article = _entry_to_article(feed_title, entry)
            key = article.url or f"{article.feed_title}|{article.title}"
            if key in seen:
                continue
            seen.add(key)
            articles.append(article)

    articles.sort(key=lambda a: a.published, reverse=True)
    return articles


__all__ = ["RssArticle", "fetch"]
