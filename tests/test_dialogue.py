"""Tests for dialogue generation: prompt rendering + LLM parsing."""

from __future__ import annotations

from datetime import datetime, timezone

from hexu.config import get_settings
from hexu.dialogue.generator import (
    BriefingContext,
    DialogueScript,
    generate_briefing_script,
    parse_dialogue,
)
from hexu.dialogue.prompts import (
    load_prompt,
    render_briefing_user_message,
)
from hexu.fetchers.calendar import CalendarEvent
from hexu.fetchers.gmail import EmailSummary
from hexu.fetchers.rss import RssArticle


def _sample_context() -> BriefingContext:
    return BriefingContext(
        user_name="Carlos",
        emails=[
            EmailSummary(
                subject="Spec review",
                sender="alice@example.com",
                snippet="Can you take a look before Thursday?",
                received_at=datetime(2026, 5, 22, 9, 0, tzinfo=timezone.utc),
                is_important=True,
            )
        ],
        events=[
            CalendarEvent(
                start=datetime(2026, 5, 22, 14, 0, tzinfo=timezone.utc),
                end=datetime(2026, 5, 22, 15, 0, tzinfo=timezone.utc),
                title="Design review",
                attendees_count=4,
            )
        ],
        articles=[
            RssArticle(
                feed_title="HN",
                title="A new approach to text-to-speech",
                summary="Open-weights model claims NotebookLM quality.",
                published=datetime(2026, 5, 22, 7, 0, tzinfo=timezone.utc),
                url="https://example.com/tts",
            )
        ],
        generated_at=datetime(2026, 5, 22, 6, 0, tzinfo=timezone.utc),
    )


def test_prompt_loads_briefing_system():
    text = load_prompt("daily-briefing-system")
    assert "HOST_A" in text
    assert "HOST_B" in text
    assert "5–7 minute" in text or "5-7 minute" in text


def test_render_briefing_user_message_snapshot():
    ctx = _sample_context()
    rendered = render_briefing_user_message(ctx)
    # Required sections
    assert "# Daily briefing context for Carlos" in rendered
    assert "## Emails (last 24h)" in rendered
    assert "## Calendar (next 24h)" in rendered
    assert "## News (RSS, last 24h)" in rendered
    # Concrete data threaded through
    assert "Spec review" in rendered
    assert "[IMPORTANT]" in rendered
    assert "Design review" in rendered
    assert "A new approach to text-to-speech" in rendered


def test_parse_dialogue_merges_consecutive_same_speaker():
    raw = """
    Some preamble nonsense.

    [HOST_A]: Morning. Today's busy.
    [HOST_A]: Three meetings clustered after lunch.
    [HOST_B]: The 2pm with design?
    [HOST_A]: Yeah, that's the one.
    """
    script = parse_dialogue(raw)
    assert isinstance(script, DialogueScript)
    assert len(script.turns) == 3
    assert script.turns[0].speaker == "HOST_A"
    assert "Today's busy" in script.turns[0].text
    assert "Three meetings" in script.turns[0].text
    assert script.turns[1].speaker == "HOST_B"
    assert script.estimated_duration_seconds >= 60


def test_parse_dialogue_tolerates_formatting_variants():
    raw = """
    **HOST_A:** Hello.
    HOST B: Hi back.
    [host_a]: Talking now.
    [host_b]: Going.
    """
    script = parse_dialogue(raw)
    assert [t.speaker for t in script.turns] == ["HOST_A", "HOST_B", "HOST_A", "HOST_B"]


def test_generate_briefing_script_with_mock_llm():
    config = get_settings()
    ctx = _sample_context()

    captured = {}

    def fake_completion(**kwargs):
        captured.update(kwargs)
        return {
            "choices": [
                {
                    "message": {
                        "content": (
                            "[HOST_A]: Morning Carlos, three things on the radar.\n"
                            "[HOST_B]: Walk me through them?\n"
                            "[HOST_A]: Alice wants the spec back by Thursday.\n"
                            "[HOST_B]: Okay, and the design review at two?\n"
                            "[HOST_A]: Four people on it, worth prepping the spec first.\n"
                        )
                    }
                }
            ]
        }

    script = generate_briefing_script(ctx, config, completion=fake_completion)
    assert len(script.turns) == 5
    assert script.turns[0].speaker == "HOST_A"
    assert captured["model"] == config.llm_model
    assert captured["messages"][0]["role"] == "system"
    assert captured["messages"][1]["role"] == "user"
    assert "Carlos" in captured["messages"][1]["content"]
