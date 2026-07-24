"""记忆工具 — MemoryTool 封装 L1（ShortTermMemory）+ L3（LongTermMemory + HybridRetriever）。

MemoryTool 供 graph 节点内部使用，也可注册为 ToolRegistry 中的 BaseTool
供 LLM 通过 function calling 调用。

用法::

    tool = MemoryTool(stm=stm, ltm=ltm, hybrid_retriever=hr)
    await tool.save_message("thread_1", "user", "你好")
    hits = await tool.recall("thread_1", "查询", top_k=5)
    profile = await tool.get_user_profile(1)
"""

from __future__ import annotations

import logging
from typing import Any

from ecoagent.infra.memory import ShortTermMemory
from ecoagent.tools.base import BaseTool, ToolSpec
from ecoagent.memory.hybrid_retriever import MemoryHit

logger = logging.getLogger(__name__)


class MemoryTool(BaseTool):
    """记忆工具 — 封装 L1/L3 记忆操作。"""

    def __init__(
        self,
        stm: ShortTermMemory | None = None,
        ltm: Any = None,
        hybrid_retriever: Any = None,
    ) -> None:
        """初始化记忆工具。

        Args:
            stm: ShortTermMemory 实例。为 None 时自动创建 fakeredis 实例。
            ltm: LongTermMemory 实例（可选，用于 get_user_profile）。
            hybrid_retriever: HybridRetriever 实例（可选，用于 recall）。
        """
        self.stm = stm or ShortTermMemory()
        self.ltm = ltm
        self.hybrid_retriever = hybrid_retriever

    # ── BaseTool 接口 ──────────────────────────────────

    @property
    def spec(self) -> ToolSpec:
        """工具定义：支持 save_message / recall / get_user_profile 三个 action。"""
        return ToolSpec(
            name="memory",
            description="记忆工具：保存消息、检索记忆、获取用户画像",
            args_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["save_message", "recall", "get_user_profile"],
                        "description": "操作类型：save_message（保存对话到短期记忆）、recall（从长期记忆检索）、get_user_profile（获取用户画像）",
                    },
                    "thread_id": {
                        "type": "string",
                        "description": "会话 ID（save_message / recall 时需要）",
                    },
                    "role": {
                        "type": "string",
                        "description": "角色（save_message 时需要）：user / assistant / system",
                    },
                    "content": {
                        "type": "string",
                        "description": "消息内容（save_message 时需要）",
                    },
                    "query": {
                        "type": "string",
                        "description": "查询文本（recall 时需要）",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回结果数量（recall 时可选，默认 3）",
                    },
                    "user_id": {
                        "type": "integer",
                        "description": "用户 ID（get_user_profile 时需要）",
                    },
                },
                "required": ["action"],
            },
        )

    async def execute(self, **kwargs: Any) -> str:
        """执行记忆工具（通过 ToolRegistry 调用时入口）。

        Args:
            action: 操作类型。
            **kwargs: 各操作所需的参数。

        Returns:
            执行结果文本，异常时返回错误描述。
        """
        action = kwargs.get("action", "")
        try:
            if action == "save_message":
                msg_id = await self.save_message(
                    thread_id=kwargs.get("thread_id", ""),
                    role=kwargs.get("role", ""),
                    content=kwargs.get("content", ""),
                )
                return f"消息已保存，msg_id={msg_id}"
            elif action == "recall":
                hits = await self.recall(
                    thread_id=kwargs.get("thread_id", ""),
                    query=kwargs.get("query", ""),
                    top_k=kwargs.get("top_k", 3),
                )
                if not hits:
                    return "未找到相关记忆"
                parts = [f"- {h['content']}（{h.get('type', 'fact')}）" for h in hits]
                return "相关记忆：\n" + "\n".join(parts)
            elif action == "get_user_profile":
                profile = await self.get_user_profile(kwargs.get("user_id", 0))
                return profile or "未找到用户画像"
            else:
                return f"未知操作：{action}"
        except Exception:
            logger.warning("MemoryTool.execute(%s) failed", action, exc_info=True)
            return f"记忆操作「{action}」执行失败"

    # ── L1 保存消息 ───────────────────────────────────

    async def save_message(self, thread_id: str, role: str, content: str) -> str:
        """保存一条消息到 L1（短期记忆），返回 msg_id。

        Args:
            thread_id: 会话 ID。
            role: 角色（user / assistant / system）。
            content: 消息内容。

        Returns:
            新生成的消息 ID。
        """
        try:
            return await self.stm.append(thread_id, role, content)
        except Exception:
            logger.warning("save_message failed", exc_info=True)
            return ""

    # ── L3 检索 ───────────────────────────────────────

    async def recall(
        self,
        thread_id: str,
        query: str,
        top_k: int = 3,
        user_id: int = 1,
    ) -> list[MemoryHit]:
        """从 L3（长期记忆）检索相关记忆，返回 MemoryHit 列表。

        Args:
            thread_id: 会话 ID（用于上下文）。
            query: 查询文本。
            top_k: 返回结果数量上限。
            user_id: 用户 ID，默认 1。由外部通过 config 传入。

        Returns:
            MemoryHit 列表，检索器不可用或异常时返回空列表。
        """
        if self.hybrid_retriever is None:
            return []
        try:
            return await self.hybrid_retriever.search(user_id, query, top_k)
        except Exception:
            logger.warning("recall failed", exc_info=True)
            return []

    # ── L3 用户画像 ───────────────────────────────────

    async def get_user_profile(self, user_id: int) -> str | None:
        """获取用户画像格式化文本。

        Args:
            user_id: 用户 ID。

        Returns:
            ``"用户信息：{name}，等级：{level}"`` 格式的字符串，
            或 None（用户不存在 / LTM 不可用 / 异常）。
        """
        if self.ltm is None:
            return None
        try:
            profile = await self.ltm.get_user_profile(user_id)
            if profile is None:
                return None
            return f"用户信息：{profile.get('name', '')}，等级：{profile.get('level', '')}"
        except Exception:
            logger.warning("get_user_profile failed for user %s", user_id, exc_info=True)
            return None
