"""Tests for the Gmail / Calendar / RSS fetchers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from hexu.config import get_settings
from hexu.fetchers.calendar import CalendarEvent, fetch as fetch_calendar
from hexu.fetchers.gmail import EmailSummary, GmailAuthError, fetch as fetch_gmail
from hexu.fetchers.rss import RssArticle, fetch as fetch_rss


# ---------- Gmail ----------


class _Executable:
    def __init__(self, payload):
        self._payload = payload

    def execute(self):
        return self._payload


class _MessagesAPI:
    def __init__(self, list_payload, get_payloads):
        self._list_payload = list_payload
        self._get_payloads = get_payloads

    def list(self, **_kwargs):
        return _Executable(self._list_payload)

    def get(self, *, userId, id, **_kwargs):
        return _Executable(self._get_payloads[id])


class _UsersAPI:
    def __init__(self, messages):
        self._messages = messages

    def messages(self):
        return self._messages


class _GmailService:
    def __init__(self, list_payload, get_payloads):
        self._users = _UsersAPI(_MessagesAPI(list_payload, get_payloads))

    def users(self):
        return self._users


def _now_ms() -> str:
    return str(int(datetime.now(tz=timezone.utc).timestamp() * 1000))


def test_gmail_fetch_returns_pydantic_summaries():
    config = get_settings()
    list_payload = {"messages": [{"id": "m1"}, {"id": "m2"}]}
    get_payloads = {
        "m1": {
            "internalDate": _now_ms(),
            "snippet": "Hello world",
            "labelIds": ["IMPORTANT", "INBOX"],
            "payload": {
                "headers": [
                    {"name": "Subject", "value": "Urgent: review please"},
                    {"name": "From", "value": "alice@example.com"},
                    {"name": "Date", "value": "Wed, 22 May 2026 10:00:00 +0000"},
                ]
            },
        },
        "m2": {
            "internalDate": _now_ms(),
            "snippet": "FYI",
            "labelIds": ["INBOX"],
            "payload": {
                "headers": [
                    {"name": "Subject", "value": "Weekly digest"},
                    {"name": "From", "value": "newsletter@example.com"},
                ]
            },
        },
    }
    service = _GmailService(list_payload, get_payloads)
    summaries = fetch_gmail(config, service=service)

    assert len(summaries) == 2
    assert all(isinstance(s, EmailSummary) for s in summaries)
    important = next(s for s in summaries if s.is_important)
    assert important.subject == "Urgent: review please"
    assert important.sender == "alice@example.com"


def test_gmail_fetch_raises_when_token_missing(tmp_path: Path):
    config = get_settings(
        google_oauth_token_path=tmp_path / "missing.json",
    )
    with pytest.raises(GmailAuthError):
        fetch_gmail(config)


# ---------- Calendar ----------


class _EventsAPI:
    def __init__(self, items):
        self._items = items

    def list(self, **_kwargs):
        return _Executable({"items": self._items})


class _CalendarService:
    def __init__(self, items):
        self._events = _EventsAPI(items)

    def events(self):
        return self._events


def test_calendar_fetch_parses_dated_and_all_day_events():
    config = get_settings()
    items = [
        {
            "summary": "Design review",
            "start": {"dateTime": "2026-05-22T14:00:00+00:00"},
            "end": {"dateTime": "2026-05-22T15:00:00+00:00"},
            "location": "Zoom",
            "attendees": [{"email": "a@x"}, {"email": "b@x"}],
            "description": "Spec walkthrough",
        },
        {
            "summary": "All-day offsite",
            "start": {"date": "2026-05-23"},
            "end": {"date": "2026-05-24"},
        },
    ]
    events = fetch_calendar(config, service=_CalendarService(items))
    assert len(events) == 2
    assert all(isinstance(e, CalendarEvent) for e in events)
    assert events[0].title == "Design review"
    assert events[0].attendees_count == 2
    assert events[1].location is None


# ---------- RSS ----------


class _FakeParser:
    """Stand-in for feedparser.parse."""

    def __init__(self, feeds: dict[str, dict]):
        self._feeds = feeds

    def parse(self, url: str):
        data = self._feeds[url]
        entries = []
        for raw in data["entries"]:
            entries.append(SimpleNamespace(**raw))
        feed = SimpleNamespace(title=data.get("title", url))
        return SimpleNamespace(feed=feed, entries=entries)


def test_rss_fetch_dedupes_by_url_and_sorts_recent_first():
    config = get_settings()
    now = datetime.now(tz=timezone.utc)
    older_struct = (now - timedelta(hours=3)).timetuple()
    newer_struct = (now - timedelta(hours=1)).timetuple()
    parser = _FakeParser(
        {
            "https://feed-a/": {
                "title": "Feed A",
                "entries": [
                    {
                        "title": "Headline 1",
                        "link": "https://feed-a/post-1",
                        "summary": "First story",
                        "published_parsed": newer_struct,
                    },
                    {
                        "title": "Headline 2",
                        "link": "https://feed-a/post-2",
                        "summary": "Second story",
                        "published_parsed": older_struct,
                    },
                ],
            },
            "https://feed-b/": {
                "title": "Feed B",
                "entries": [
                    {
                        "title": "Duplicate of headline 1",
                        "link": "https://feed-a/post-1",  # dupe URL → should drop
                        "summary": "Cross-post",
                        "published_parsed": older_struct,
                    },
                ],
            },
        }
    )
    articles = fetch_rss(
        config, parser=parser, feeds=["https://feed-a/", "https://feed-b/"]
    )
    assert len(articles) == 2
    assert all(isinstance(a, RssArticle) for a in articles)
    # Sorted recent-first
    assert articles[0].title == "Headline 1"
