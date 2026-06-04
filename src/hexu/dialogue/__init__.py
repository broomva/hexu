"""Dialogue script generation (LLM + prompt templates)."""

from hexu.dialogue.generator import (
    BriefingContext,
    DialogueScript,
    DialogueTurn,
    generate_briefing_script,
    generate_topic_script,
)

__all__ = [
    "BriefingContext",
    "DialogueScript",
    "DialogueTurn",
    "generate_briefing_script",
    "generate_topic_script",
]
