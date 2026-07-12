"""知识库搜索工具 — KBSearchTool"""

try:
    from ecoagent.rag import kb_rag
except ImportError:
    kb_rag = None

from ecoagent.tools.base import BaseTool, ToolSpec


class KBSearchTool(BaseTool):
    """从知识库中检索相关信息"""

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

        if kb_rag is None or not hasattr(kb_rag, "retrieve"):
            return "知识库暂不可用（RAG 系统未就绪）"

        try:
            results = await kb_rag.retrieve(query, top_k=top_k)
        except Exception as e:
            return f"知识库检索失败：{e}"

        if not results:
            return f"未找到与「{query}」相关的知识库内容"

        lines = [f"知识库搜索结果（关键词：{query}）：\n"]
        for i, r in enumerate(results, 1):
            content = r.get("content", "")
            score = r.get("score", 0)
            source = r.get("source", "")
            lines.append(f"{i}. {content}\n")
            lines.append(f"   相关度: {score:.2f}  |  来源: {source}\n")

        return "\n".join(lines)
