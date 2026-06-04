#!/usr/bin/env python3
"""One-time Google OAuth wizard for hexu (Gmail + Calendar)."""

from __future__ import annotations

import sys
from pathlib import Path

from hexu.config import get_settings
from hexu.fetchers.calendar import CALENDAR_SCOPES
from hexu.fetchers.gmail import GMAIL_SCOPES

SCOPES = sorted(set(GMAIL_SCOPES + CALENDAR_SCOPES))


def main() -> int:
    config = get_settings()
    client_secret = config.google_oauth_client_secret_path

    if not client_secret.exists():
        print(
            "client_secret.json not found at:",
            client_secret,
            "",
            "Step 1: go to https://console.cloud.google.com/",
            "Step 2: create (or select) a project.",
            "Step 3: enable the Gmail API and Google Calendar API.",
            "Step 4: APIs & Services → Credentials → Create OAuth client ID",
            "        application type 'Desktop app'. Download the JSON.",
            f"Step 5: save the downloaded file as {client_secret}",
            "Step 6: rerun this command.",
            sep="\n",
        )
        return 1

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore[import-not-found]
    except ImportError:
        print(
            "google-auth-oauthlib is not installed. Run `uv sync` from the project root first.",
            file=sys.stderr,
        )
        return 2

    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), SCOPES)
    credentials = flow.run_local_server(port=0)

    token_path: Path = config.google_oauth_token_path
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")
    print(f"Token cached at {token_path}")
    print("You can now run: hexu brief")
    return 0


if __name__ == "__main__":
    sys.exit(main())
