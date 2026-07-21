"""Checkpoint 包装器 — MemorySaver 带优雅降级"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver


def create_checkpointer() -> Any:
    """创建 MemorySaver checkpointer。

    Returns:
        MemorySaver 实例。创建失败时返回 None（降级为无 checkpoint 模式）。

    Note:
        MemorySaver 是纯内存 checkpointer，写入不会失败。
        此包装保持与未来持久化 Checkpointer（如 SqliteSaver）一致的降级模式。
    """
    try:
        return MemorySaver()
    except Exception:
        return None
