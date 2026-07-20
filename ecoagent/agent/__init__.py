"""Agent 层 — LangGraph 图定义 + CustomerServiceAgent 实现"""

import json
from typing import Annotated, Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.messages import BaseMessage as LangChainBaseMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from sqlalchemy.ext.asyncio import AsyncSession
from typing_extensions import TypedDict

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

# ── Supervisor 架构导出 ──────────────────────────────

from ecoagent.agent.state import SupervisorState  # noqa: E402, F401
from ecoagent.agent.graph import build_supervisor_graph  # noqa: E402, F401


# ── Agent State ──────────────────────────────────────────


class AgentState(TypedDict):
    """LangGraph Agent 状态"""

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
    """电商客服 Agent — LangGraph 图驱动的工具调用 Agent。

    用法:
        agent = CustomerServiceAgent(config, session)
        response = await agent.chat("搜索华为手机")
    """

    def __init__(
        self,
        config: Config,
        session: AsyncSession,
        llm_client: LLMClient | None = None,
    ):
        self.config = config
        self.session = session
        self.llm_client = llm_client or create_llm_client(config)
        self._messages: list[LangChainBaseMessage] = []
        self.graph = self._build_graph()

    # ── 图构建 ───────────────────────────────────────

    def _build_graph(self) -> StateGraph:
        """构建并编译 Agent 图。"""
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
        """处理用户输入并返回 Agent 回复（维护会话历史）。"""
        if not user_input.strip():
            raise ValueError("用户输入不能为空")

        self._messages.append(HumanMessage(content=user_input))

        result = await self.graph.ainvoke({"messages": self._messages.copy(), "times": 0})

        # 更新会话历史
        self._messages = result["messages"]

        # 返回最后一条 AIMessage 的内容
        last_msg = self._messages[-1]
        return last_msg.content if last_msg.content else ""

    def get_conversation_history(self) -> list[LangChainBaseMessage]:
        """获取当前会话历史。"""
        return self._messages.copy()

    def reset_conversation(self) -> None:
        """重置会话历史。"""
        self._messages = []
