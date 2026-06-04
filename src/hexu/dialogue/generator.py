"""Dialogue script generation via LiteLLM."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from hexu.config import Settings
from hexu.dialogue.prompts import load_prompt, render_briefing_user_message
from hexu.fetchers.calendar import CalendarEvent
from hexu.fetchers.gmail import EmailSummary
from hexu.fetchers.rss import RssArticle


class BriefingContext(BaseModel):
    """All source material the LLM needs to write the briefing script."""

    user_name: str
    emails: list[EmailSummary] = Field(default_factory=list)
    events: list[CalendarEvent] = Field(default_factory=list)
    articles: list[RssArticle] = Field(default_factory=list)
    generated_at: datetime


class DialogueTurn(BaseModel):
    """A single line of dialogue, attributed to one host."""

    speaker: Literal["HOST_A", "HOST_B"]
    text: str

    @field_validator("text")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Dialogue turn text cannot be empty")
        return value


class DialogueScript(BaseModel):
    """The full dialogue script + duration estimate."""

    turns: list[DialogueTurn]
    estimated_duration_seconds: int

    @field_validator("turns")
    @classmethod
    def _validate_alternating(cls, value: list[DialogueTurn]) -> list[DialogueTurn]:
        if not value:
            raise ValueError("DialogueScript must contain at least one turn")
        for prev, curr in zip(value, value[1:]):
            if prev.speaker == curr.speaker:
                # Don't hard-fail — LLMs occasionally double a speaker.
                # Merge such pairs by raising so the caller can decide.
                raise ValueError(
                    f"Consecutive turns by {prev.speaker}; expected alternation"
                )
        return value


# Regex tolerant of [HOST_A]:, **HOST_A:**, HOST A:, host_a:, etc.
_LINE_RE = re.compile(
    r"^\s*[\[\*]*\s*(host[_\s]?[ab])\s*[\]\*]*\s*:\s*(.+)$",
    flags=re.IGNORECASE,
)


def _normalize_speaker(raw: str) -> Literal["HOST_A", "HOST_B"]:
    token = raw.lower().replace(" ", "_")
    return "HOST_A" if token.endswith("a") else "HOST_B"


def _estimate_duration(turns: list[DialogueTurn]) -> int:
    """Rough estimate at ~155 wpm spoken rate."""
    total_words = sum(len(t.text.split()) for t in turns)
    minutes = total_words / 155.0
    return max(60, int(round(minutes * 60)))


def parse_dialogue(raw: str) -> DialogueScript:
    """Parse LLM output into a DialogueScript.

    Tolerant of leading prose; ignores lines that don't match the host pattern.
    Merges consecutive same-speaker lines into a single turn so we don't
    fail validation on minor LLM hiccups.
    """
    turns: list[DialogueTurn] = []
    for line in raw.splitlines():
        match = _LINE_RE.match(line)
        if not match:
            continue
        speaker = _normalize_speaker(match.group(1))
        text = match.group(2).strip()
        if not text:
            continue
        if turns and turns[-1].speaker == speaker:
            turns[-1] = DialogueTurn(
                speaker=speaker, text=f"{turns[-1].text} {text}"
            )
        else:
            turns.append(DialogueTurn(speaker=speaker, text=text))

    if not turns:
        raise ValueError(
            "No dialogue lines could be parsed from the LLM output. "
            "Expected lines like `[HOST_A]: ...` and `[HOST_B]: ...`."
        )

    return DialogueScript(turns=turns, estimated_duration_seconds=_estimate_duration(turns))


def _call_llm(
    *,
    system_prompt: str,
    user_message: str,
    config: Settings,
    completion: Any | None = None,
) -> str:
    """Single LLM call via LiteLLM. ``completion`` is injectable for tests."""
    if completion is None:
        from litellm import completion as _completion  # type: ignore[import-not-found]

        completion = _completion

    kwargs: dict[str, Any] = {
        "model": config.llm_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": 0.7,
    }
    if config.gemini_api_key:
        kwargs["api_key"] = config.gemini_api_key

    response = completion(**kwargs)
    # LiteLLM responses follow the OpenAI shape
    return response["choices"][0]["message"]["content"]


def generate_briefing_script(
    context: BriefingContext,
    config: Settings,
    *,
    completion: Any | None = None,
) -> DialogueScript:
    """Generate a daily-briefing dialogue from the gathered context."""
    system_prompt = load_prompt("daily-briefing-system")
    user_message = render_briefing_user_message(context)
    raw = _call_llm(
        system_prompt=system_prompt,
        user_message=user_message,
        config=config,
        completion=completion,
    )
    return parse_dialogue(raw)


def generate_topic_script(
    topic: str,
    config: Settings,
    *,
    completion: Any | None = None,
) -> DialogueScript:
    """Generate a free-form topic-exploration dialogue."""
    system_prompt = load_prompt("topic-explore-system")
    user_message = f"Topic to explore: {topic}\n\nProduce an 8–12 minute two-host dialogue."
    raw = _call_llm(
        system_prompt=system_prompt,
        user_message=user_message,
        config=config,
        completion=completion,
    )
    return parse_dialogue(raw)


__all__ = [
    "BriefingContext",
    "DialogueScript",
    "DialogueTurn",
    "generate_briefing_script",
    "generate_topic_script",
    "parse_dialogue",
]
