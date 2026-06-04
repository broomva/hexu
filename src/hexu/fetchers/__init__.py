"""Source fetchers for daily briefing inputs (Gmail, Calendar, RSS)."""

from hexu.fetchers.calendar import CalendarEvent, fetch as fetch_calendar
from hexu.fetchers.gmail import EmailSummary, fetch as fetch_gmail
from hexu.fetchers.rss import RssArticle, fetch as fetch_rss

__all__ = [
    "CalendarEvent",
    "EmailSummary",
    "RssArticle",
    "fetch_calendar",
    "fetch_gmail",
    "fetch_rss",
]
