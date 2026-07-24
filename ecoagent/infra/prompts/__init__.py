"""Prompt 模板统一管理 — 所有 LLM prompt 以 .md 格式存放于此。"""

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent


def _read_prompt(name: str) -> str:
    """Read a prompt .md file and return its content."""
    path = _PROMPTS_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8").strip()


EXTRACT_SYSTEM_PROMPT = _read_prompt("extract_system")
"""System prompt for entity/relation extraction."""

ROUTING_SYSTEM_PROMPT = _read_prompt("router")
"""System prompt for Supervisor intent routing."""

_SYNTHESIZE_RAW = _read_prompt("synthesize")
"""Raw content of synthesize.md (two sections separated by ---)."""

_sections = _SYNTHESIZE_RAW.split("\n---\n")
SYNTHESIZE_PROMPT = _sections[0]
"""System prompt for Supervisor response synthesis (multi-worker)."""

GENERAL_PROMPT = _sections[1] if len(_sections) > 1 else ""
"""System prompt for general (chitchat/greeting) intent."""

DISTILL_PROMPT = _read_prompt("distill")
"""System prompt for SessionDistiller — fact/preference/profile extraction."""

SUMMARIZE_PROMPT = _read_prompt("summarize")
"""System prompt for conversation history summary compression."""

__all__ = [
    "EXTRACT_SYSTEM_PROMPT",
    "ROUTING_SYSTEM_PROMPT",
    "SYNTHESIZE_PROMPT",
    "GENERAL_PROMPT",
    "DISTILL_PROMPT",
]
