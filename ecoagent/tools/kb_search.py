"""知识库搜索工具 — KBSearchTool"""

import logging

from ecoagent.rag.kb_rag import KBRAG
from ecoagent.tools.base import BaseTool, ToolSpec

logger = logging.getLogger(__name__)


class KBSearchTool(BaseTool):
    """从知识库中检索相关信息"""

    def __init__(self) -> None:
        self._kb: KBRAG | None = None

    def _ensure_kb(self) -> KBRAG | None:
        if self._kb is not None:
            return self._kb
        try:
            self._kb = KBRAG.from_config()
        except Exception:
            logger.warning("KBRAG.from_config() failed", exc_info=True)
        return self._kb

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="kb_search",
            description="从知识库中检索相关信息，如退换货政策、配送说明、会员权益、FAQ、商品规格等",
            args_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索查询语句"},
                    "top_k": {"type": "integer", "description": "返回结果数量"},
                },
                "required": ["query"],
            },
        )

    async def execute(self, **kwargs) -> str:
        query = kwargs.get("query", "")
        top_k = kwargs.get("top_k", 3)

        if not query:
            return "请提供搜索关键词"

        kb = self._ensure_kb()
        if kb is None:
            return "知识库暂不可用（RAG 系统未就绪）"

        try:
            return kb.retrieve(query, top_k=top_k)
        except Exception as e:
            return f"知识库检索失败：{e}"
