"""Gmail fetcher — pulls last N hours of important emails via the Gmail API."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from hexu.config import Settings

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class EmailSummary(BaseModel):
    """Compact representation of a single email for the dialogue context."""

    subject: str
    sender: str
    snippet: str
    received_at: datetime
    is_important: bool = Field(default=False, description="True if Gmail flagged IMPORTANT")


class GmailAuthError(RuntimeError):
    """Raised when the cached OAuth token is missing or invalid."""


def _load_credentials(config: Settings) -> Any:
    """Load OAuth credentials from the cached token path.

    Imports are lazy to keep test import overhead low and to make
    google deps optional at module load time.
    """
    token_path: Path = config.google_oauth_token_path
    if not token_path.exists():
        raise GmailAuthError(
            f"OAuth token not found at {token_path}. "
            "Run `hexu setup-oauth` to authorize Gmail access."
        )
    from google.oauth2.credentials import Credentials  # type: ignore[import-not-found]

    return Credentials.from_authorized_user_file(str(token_path), GMAIL_SCOPES)


def _build_service(credentials: Any) -> Any:
    from googleapiclient.discovery import build  # type: ignore[import-not-found]

    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def _decode_snippet(raw_snippet: str | None) -> str:
    if not raw_snippet:
        return ""
    return raw_snippet.strip()


def _parse_received_at(internal_date_ms: str | None, header_date: str | None) -> datetime:
    if internal_date_ms:
        try:
            return datetime.fromtimestamp(int(internal_date_ms) / 1000, tz=timezone.utc)
        except (ValueError, TypeError):
            pass
    if header_date:
        try:
            return parsedate_to_datetime(header_date)
        except (TypeError, ValueError):
            pass
    return datetime.now(tz=timezone.utc)


def _parse_message(message: dict[str, Any]) -> EmailSummary:
    headers = {h["name"].lower(): h["value"] for h in message.get("payload", {}).get("headers", [])}
    label_ids = message.get("labelIds", [])
    return EmailSummary(
        subject=headers.get("subject", "(no subject)"),
        sender=headers.get("from", "unknown"),
        snippet=_decode_snippet(message.get("snippet")),
        received_at=_parse_received_at(message.get("internalDate"), headers.get("date")),
        is_important="IMPORTANT" in label_ids,
    )


def fetch(config: Settings, *, service: Any | None = None) -> list[EmailSummary]:
    """Fetch summaries of emails received in the last ``gmail_lookback_hours``.

    Parameters
    ----------
    config:
        Application settings.
    service:
        Optional pre-built Gmail API service (for testing). When omitted,
        credentials are loaded from disk.

    Returns
    -------
    list[EmailSummary]
        Most-recent first, capped to a reasonable default of 50 messages.
    """
    if service is None:
        credentials = _load_credentials(config)
        service = _build_service(credentials)

    cutoff = datetime.now(tz=timezone.utc) - timedelta(hours=config.gmail_lookback_hours)
    query = f"newer_than:{config.gmail_lookback_hours}h"

    response = (
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=50)
        .execute()
    )
    message_refs = response.get("messages", [])

    summaries: list[EmailSummary] = []
    for ref in message_refs:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=ref["id"], format="metadata", metadataHeaders=["Subject", "From", "Date"])
            .execute()
        )
        summary = _parse_message(msg)
        if summary.received_at >= cutoff:
            summaries.append(summary)

    summaries.sort(key=lambda s: s.received_at, reverse=True)
    return summaries


# Re-exported for testing convenience
__all__ = ["EmailSummary", "GmailAuthError", "fetch", "GMAIL_SCOPES"]
