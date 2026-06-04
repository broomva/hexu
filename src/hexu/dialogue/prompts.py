"""Prompt template loading."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"


@lru_cache(maxsize=8)
def load_prompt(name: str) -> str:
    """Load a prompt template by file stem (without .md)."""
    path = PROMPTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def render_briefing_user_message(context: object) -> str:
    """Render the user-message portion of the daily-briefing prompt.

    ``context`` is expected to be a ``BriefingContext`` instance, but we
    accept ``object`` here to avoid a circular import.
    """
    # Lazy import to break the cycle dialogue.prompts <-> dialogue.generator
    from hexu.dialogue.generator import BriefingContext

    if not isinstance(context, BriefingContext):
        raise TypeError("context must be a BriefingContext")

    lines: list[str] = []
    lines.append(f"# Daily briefing context for {context.user_name}")
    lines.append(f"Generated at: {context.generated_at.isoformat()}")
    lines.append("")

    lines.append("## Emails (last 24h)")
    if not context.emails:
        lines.append("- (no emails)")
    else:
        for email in context.emails:
            marker = " [IMPORTANT]" if email.is_important else ""
            lines.append(
                f"- {email.received_at.isoformat()} | {email.sender} | "
                f"{email.subject}{marker}\n  snippet: {email.snippet}"
            )
    lines.append("")

    lines.append("## Calendar (next 24h)")
    if not context.events:
        lines.append("- (no events)")
    else:
        for event in context.events:
            loc = f" @ {event.location}" if event.location else ""
            atts = f" ({event.attendees_count} attendees)" if event.attendees_count else ""
            lines.append(
                f"- {event.start.isoformat()}–{event.end.isoformat()} | "
                f"{event.title}{loc}{atts}"
            )
    lines.append("")

    lines.append("## News (RSS, last 24h)")
    if not context.articles:
        lines.append("- (no articles)")
    else:
        for article in context.articles[:15]:
            lines.append(
                f"- [{article.feed_title}] {article.title}\n  "
                f"{article.url}\n  summary: {article.summary[:300]}"
            )

    lines.append("")
    lines.append("Produce a two-host briefing dialogue per the system prompt.")
    return "\n".join(lines)


__all__ = ["PROMPTS_DIR", "load_prompt", "render_briefing_user_message"]
