"""Google Calendar fetcher — events from now through ``calendar_lookahead_hours``."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, Field

from hexu.config import Settings
from hexu.fetchers.gmail import GmailAuthError  # reuse the same auth error

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]


class CalendarEvent(BaseModel):
    """A single calendar event for context."""

    start: datetime
    end: datetime
    title: str
    location: str | None = None
    attendees_count: int = Field(default=0, ge=0)
    description: str | None = None


def _load_credentials(config: Settings) -> Any:
    if not config.google_oauth_token_path.exists():
        raise GmailAuthError(
            f"OAuth token not found at {config.google_oauth_token_path}. "
            "Run `hexu setup-oauth` to authorize Calendar access."
        )
    from google.oauth2.credentials import Credentials  # type: ignore[import-not-found]

    return Credentials.from_authorized_user_file(
        str(config.google_oauth_token_path), CALENDAR_SCOPES
    )


def _build_service(credentials: Any) -> Any:
    from googleapiclient.discovery import build  # type: ignore[import-not-found]

    return build("calendar", "v3", credentials=credentials, cache_discovery=False)


def _parse_event_time(value: dict[str, Any]) -> datetime:
    raw = value.get("dateTime") or value.get("date")
    if not raw:
        return datetime.now(tz=timezone.utc)
    # All-day events come back as YYYY-MM-DD with no timezone.
    if len(raw) == 10:
        return datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _parse_event(item: dict[str, Any]) -> CalendarEvent:
    attendees = item.get("attendees") or []
    return CalendarEvent(
        start=_parse_event_time(item.get("start", {})),
        end=_parse_event_time(item.get("end", {})),
        title=item.get("summary", "(no title)"),
        location=item.get("location"),
        attendees_count=len(attendees),
        description=item.get("description"),
    )


def fetch(config: Settings, *, service: Any | None = None) -> list[CalendarEvent]:
    """Fetch events between now and now + ``calendar_lookahead_hours``."""
    if service is None:
        credentials = _load_credentials(config)
        service = _build_service(credentials)

    now = datetime.now(tz=timezone.utc)
    upper = now + timedelta(hours=config.calendar_lookahead_hours)

    response = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=now.isoformat(),
            timeMax=upper.isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=50,
        )
        .execute()
    )

    items = response.get("items", [])
    return [_parse_event(item) for item in items]


__all__ = ["CalendarEvent", "fetch", "CALENDAR_SCOPES"]
