"""Agent 层 — CustomerServiceAgent（向后兼容）+ Supervisor 图导出"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.messages import BaseMessage as LangChainBaseMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from sqlalchemy.ext.asyncio import AsyncSession
from typing_extensions import TypedDict

from ecoagent.agent.checkpoint import create_checkpointer
from ecoagent.agent.graph import build_supervisor_graph
from ecoagent.agent.state import SupervisorState
from ecoagent.config import Config
from ecoagent.infra.llm import LLMClient, Message, create_llm_client
from ecoagent.tools import (
    TOOL_DEFINITIONS,
    cancel_order,
    get_order_status,
    get_product_detail,
    get_user_membership,
    get_user_orders,
    kb_search,
    logistics_track,
    search_products,
)


# ── Agent State（旧版，向后兼容） ────────────────────────


class AgentState(TypedDict):
    """LangGraph Agent 状态（旧版单 Agent 图用）"""

    messages: Annotated[list, add_messages]
    times: int


# ── Tool Registry ────────────────────────────────────────


_TOOL_FUNCTIONS: dict[str, Any] = {
    "search_products": search_products,
    "get_product_detail": get_product_detail,
    "get_order_status": get_order_status,
    "get_user_orders": get_user_orders,
    "cancel_order": cancel_order,
    "get_user_membership": get_user_membership,
    "kb_search": kb_search,
    "logistics_track": logistics_track,
}


def _serialize_result(result: Any) -> str:
    """将工具函数的返回值序列化为 JSON 字符串。

    支持 SQLAlchemy 模型对象、列表、基本类型等。
    """
    if result is None:
        return json.dumps(None, ensure_ascii=False)

    def _to_dict(obj: Any) -> Any:
        """递归将 SQLAlchemy 模型转换为 dict。"""
        if hasattr(obj, "_sa_instance_state"):
            # SQLAlchemy 模型实例 → dict
            return {c.key: getattr(obj, c.key) for c in obj.__table__.columns}
        if isinstance(obj, list):
            return [_to_dict(item) for item in obj]
        if isinstance(obj, dict):
            return {k: _to_dict(v) for k, v in obj.items()}
        if isinstance(obj, tuple):
            return tuple(_to_dict(item) for item in obj)
        return obj

    serializable = _to_dict(result)
    return json.dumps(serializable, ensure_ascii=False, default=str)


def _lc_to_infra_message(lc_msg: LangChainBaseMessage) -> Message:
    """将 LangChain BaseMessage 转换为 infra Message。"""
    return Message(role=lc_msg.type, content=lc_msg.content or "")


def _messages_to_infra(messages: list[LangChainBaseMessage]) -> list[Message]:
    """将 LangChain 消息列表转换为 infra 消息列表。"""
    return [_lc_to_infra_message(m) for m in messages]


# ── CustomerServiceAgent ────────────────────────────────


class CustomerServiceAgent:
    """电商客服 Agent — 向后兼容的旧版接口。

    公共 API（chat / get_conversation_history / reset_conversation）签名不变。
    内部使用 Supervisor 多 Agent 图（Task 3.4+）。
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

        # 旧版单 Agent 图（向后兼容，供已有测试使用）
        self.graph = self._build_legacy_graph()

        # ── 运行时依赖 ──
        from ecoagent.tools import create_registry

        self._tool_registry = create_registry(self.session)

        # ── Worker 注册表 ──
        from ecoagent.agent.agents.order import OrderAgent
        from ecoagent.agent.agents.policy import PolicyAgent
        from ecoagent.agent.agents.product import ProductAgent

        self._worker_registry: dict[str, Any] = {
            "product": ProductAgent(),
            "order": OrderAgent(),
            "policy": PolicyAgent(),
        }

        # Supervisor 多 Agent 图（含 Worker 节点 + Checkpoint）
        self._checkpointer = create_checkpointer()
        self.supervisor_graph = build_supervisor_graph(
            llm_client=self.llm_client,
            worker_registry=self._worker_registry,
            checkpointer=self._checkpointer,
        )

    # ── 旧版图构建（向后兼容） ───────────────────────

    def _build_legacy_graph(self) -> StateGraph:
        """构建并编译旧版单 Agent 图（保持 call_llm / execute_tools 节点）。"""
        builder = StateGraph(AgentState)

        builder.add_node("call_llm", self.call_llm)
        builder.add_node("execute_tools", self.execute_tools)

        builder.set_entry_point("call_llm")

        builder.add_conditional_edges(
            "call_llm",
            self.should_continue,
            {
                "continue": "execute_tools",
                "end": END,
            },
        )
        builder.add_edge("execute_tools", "call_llm")

        return builder.compile()

    # ── Node: call_llm ─────────────────────────────────

    async def call_llm(self, state: AgentState) -> dict:
        """调用 LLM，传入消息历史和工具定义。"""
        messages = state["messages"]
        infra_messages = _messages_to_infra(messages)

        response = await self.llm_client.chat_with_tools(
            messages=infra_messages,
            tools=TOOL_DEFINITIONS,
        )

        times = state.get("times", 0) + 1

        if times > 10:
            return {
                "messages": [AIMessage(content="系统繁忙，请简化问题后重试")],
                "times": times,
            }

        # 构建 AIMessage
        ai_kwargs: dict[str, Any] = {"content": response.content or ""}
        if response.tool_calls:
            ai_kwargs["tool_calls"] = [
                {
                    "id": tc.id,
                    "name": tc.function["name"],
                    "args": json.loads(tc.function["arguments"]),
                }
                for tc in response.tool_calls
            ]

        return {"messages": [AIMessage(**ai_kwargs)], "times": times}

    # ── Node: execute_tools ────────────────────────────

    async def execute_tools(self, state: AgentState) -> dict:
        """执行 LLM 请求的工具调用，返回工具结果消息。"""
        messages = state["messages"]
        last_message = messages[-1]

        if not isinstance(last_message, AIMessage) or not last_message.tool_calls:
            return {"messages": []}

        tool_messages: list[ToolMessage] = []
        for tc in last_message.tool_calls:
            tool_name = tc["name"]
            tool_args = tc["args"]
            tool_call_id = tc["id"]

            result = await self._execute_tool(tool_name, tool_args)
            tool_messages.append(ToolMessage(content=result, tool_call_id=tool_call_id))

        return {"messages": tool_messages}

    async def _execute_tool(self, tool_name: str, args: dict) -> str:
        """执行单个工具，返回序列化后的结果字符串。"""
        func = _TOOL_FUNCTIONS.get(tool_name)
        if func is None:
            return f"错误：未知工具 '{tool_name}'"

        try:
            result = await func(self.session, **args)
            return _serialize_result(result)
        except Exception as e:
            return f"错误：工具执行失败 — {e}"

    # ── 条件路由 ──────────────────────────────────────

    def should_continue(self, state: AgentState) -> Literal["continue", "end"]:
        """判断是否继续执行工具。"""
        messages = state["messages"]
        last_message = messages[-1]

        if (
            isinstance(last_message, AIMessage)
            and last_message.tool_calls
            and len(last_message.tool_calls) > 0
            and state.get("times", 0) <= 10
        ):
            return "continue"
        return "end"

    # ── 高层接口 ──────────────────────────────────────

    async def chat(self, user_input: str) -> str:
        """处理用户输入并返回 Agent 回复（维护会话历史）。

        内部使用 Supervisor 多 Agent 图实现路由 + Worker 执行 + 合成。
        """
        if not user_input.strip():
            raise ValueError("用户输入不能为空")

        # 追加用户消息到会话历史
        self._messages.append(HumanMessage(content=user_input))

        # 构建 Supervisor 图初始状态（不含运行时依赖——已移到 config）
        init_state: dict[str, Any] = {
            "messages": list(self._messages),
            "times": 0,
            "routing_decision": None,
            "plan": None,
            "worker_results": {},
            "current_phase": "routing",
            "_final_response": "",
        }

        result = await self.supervisor_graph.ainvoke(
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

        # 提取最终回复
        response = result.get("_final_response", "")

        # 构建 AIMessage 加入会话历史，保持向后兼容
        if response:
            self._messages.append(AIMessage(content=response))

        return response

    def get_conversation_history(self) -> list[LangChainBaseMessage]:
        """获取当前会话历史。"""
        return self._messages.copy()

    def reset_conversation(self) -> None:
        """重置会话历史和 checkpoint。"""
        self._messages = []
        # 生成新 thread_id 丢弃旧的 checkpoint 状态
        import uuid

        self.thread_id = str(uuid.uuid4())


# ── 导出 ─────────────────────────────────────────────────


__all__ = [
    "AgentState",
    "SupervisorState",
    "CustomerServiceAgent",
    "build_supervisor_graph",
]
