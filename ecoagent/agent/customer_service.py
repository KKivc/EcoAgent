"""CustomerServiceAgent — Supervisor 多 Agent 架构的公共接口。

Plan-03 重构后，内部使用 Supervisor 图（build_supervisor_graph）进行
意图路由 → Worker 执行 → 结果合成，不再维护旧版单 Agent 图。"""

from __future__ import annotations

import uuid

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.messages import BaseMessage as LangChainBaseMessage
from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.agent.checkpoint import create_checkpointer
from ecoagent.agent.graph import build_supervisor_graph
from ecoagent.config import Config
from ecoagent.infra.llm import LLMClient, create_llm_client


class CustomerServiceAgent:
    """电商客服 Agent — Supervisor 多 Agent 架构。

    内部使用 Supervisor 图实现路由 + Worker 执行 + 合成。
    公共 API（chat / get_conversation_history / reset_conversation）签名不变。
    """

    def __init__(
        self,
        config: Config,
        session: AsyncSession,
        llm_client: LLMClient | None = None,
        thread_id: str | None = None,
    ):
        self.config = config
        self.session = session
        self.llm_client = llm_client or create_llm_client(config)
        self.thread_id = thread_id
        self._messages: list[LangChainBaseMessage] = []

        # ── 运行时依赖 ──
        from ecoagent.tools import create_registry

        self._tool_registry = create_registry(self.session)

        # ── Worker 注册表 ──
        from ecoagent.agent.agents.order import OrderAgent
        from ecoagent.agent.agents.policy import PolicyAgent
        from ecoagent.agent.agents.product import ProductAgent

        self._worker_registry: dict[str, object] = {
            "product": ProductAgent(),
            "order": OrderAgent(),
            "policy": PolicyAgent(),
        }

        # Supervisor 多 Agent 图
        self._checkpointer = create_checkpointer()
        self.graph = build_supervisor_graph(
            llm_client=self.llm_client,
            worker_registry=self._worker_registry,
            checkpointer=self._checkpointer,
        )

    # ── 高层接口 ──

    async def chat(self, user_input: str) -> str:
        """处理用户输入并返回 Agent 回复（维护会话历史）。"""
        if not user_input.strip():
            raise ValueError("用户输入不能为空")

        self._messages.append(HumanMessage(content=user_input))

        init_state: dict[str, object] = {
            "messages": list(self._messages),
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
            "_final_response": "",
            "working_memory": {
                "intent": {},
                "entities": {},
                "execution": {"phase": "routing", "errors": []},
                "reasoning_trail": [],
            },
        }

        result = await self.graph.ainvoke(
            init_state,
            config={
                "configurable": {
                    "thread_id": self.thread_id or "default",
                    "_tool_registry": self._tool_registry,
                    "_llm_client": self.llm_client,
                    "_db_session": self.session,
                    "_config": {
                        "api_key": self.config.llm_api_key,
                        "model": self.config.llm_model,
                    },
                }
            },
        )

        response = result.get("_final_response", "")
        if response:
            self._messages.append(AIMessage(content=response))
        return response

    def get_conversation_history(self) -> list[LangChainBaseMessage]:
        """获取当前会话历史。"""
        return self._messages.copy()

    def reset_conversation(self) -> None:
        """重置会话历史和 checkpoint。"""
        self._messages = []
        self.thread_id = str(uuid.uuid4())


__all__ = [
    "CustomerServiceAgent",
]
