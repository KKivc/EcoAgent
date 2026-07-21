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

SYNTHESIZE_PROMPT = _read_prompt("synthesize")
"""System prompt for Supervisor response synthesis."""

__all__ = [
    "EXTRACT_SYSTEM_PROMPT",
    "ROUTING_SYSTEM_PROMPT",
    "SYNTHESIZE_PROMPT",
]
