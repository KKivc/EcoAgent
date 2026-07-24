"""BaseWorkerAgent — 抽象基类与数据模型。"""

from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ecoagent.infra.llm import LLMClient, Message
from ecoagent.tools.registry import ToolRegistry


@dataclass
class WorkerContext:
    """Worker 执行上下文 —— 每个 Worker 进程在隔离的上下文中运行。"""

    config: dict[str, Any]
    """运行时配置，如 LLM API key、model 等。"""

    db_session: AsyncSession | None = None
    """数据库会话（可选）。"""

    llm_client: LLMClient | None = None
    """LLM 客户端（可选，Worker 自行创建时可为 None）。"""

    tool_registry: ToolRegistry | None = None
    """工具注册表（可选，用于执行 Worker 工具）。"""

    chat_history: list[dict] | None = None
    """L1 短时记忆：最近对话历史 [{role, content}, ...]，用于上下文理解。"""

    user_context: dict | None = None
    """L3 长时记忆：{profile: str, memories: list[str]}，含用户画像和检索事实。"""


@dataclass
class WorkerResult:
    """Worker 执行结果。"""

    response: str = ""
    """最终回复文本。"""

    messages: list[dict] = field(default_factory=list)
    """Worker 内部消息历史（用于 Trace 和调试）。"""

    error: str | None = None
    """错误信息；为 None 表示成功。"""

    trace_steps: list[dict] = field(default_factory=list)
    """执行步骤追踪（ToolCall、LLM 调用记录）。"""

    @property
    def success(self) -> bool:
        """是否执行成功（无错误）。"""
        return self.error is None


class BaseWorkerAgent(ABC):
    """Worker Agent 抽象基类。

    所有领域 Worker（ProductAgent / OrderAgent / PolicyAgent）继承此类，
    实现各自的 name、system_prompt、available_tools 和 process 方法。
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Worker 唯一标识名称（如 "product"、"order"、"policy"）。"""
        ...

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Worker 系统 Prompt。"""
        ...

    MAX_REACT_ROUNDS: int = 15
    """ReAct 循环最大轮次（安全阀，防止无限循环）。"""

    MAX_REACT_TOKENS: int = 8000
    """ReAct 循环累计 token 上限（含 prompt + completion）。"""

    TOOL_TIMEOUT: int = 30
    """单次工具执行超时（秒）。"""

    @property
    @abstractmethod
    def available_tools(self) -> list[str]:
        """Worker 可使用的工具名称列表（对应 ToolRegistry 中的注册名）。"""
        ...

    async def process(self, user_input: str, context: WorkerContext) -> WorkerResult:
        """执行 Worker 处理流程（ReAct 循环）。

        内部 ReAct 循环：call_llm → execute_tools → should_continue（最多 MAX_REACT_ROUNDS 轮）。
        所有异常捕获后返回 WorkerResult(error=...)，不抛出。

        Args:
            user_input: 用户输入文本。
            context: Worker 执行上下文。

        Returns:
            WorkerResult — 包含响应、消息历史、错误信息、执行追踪。
        """
        # 1. 配置校验
        config_err = self.validate_config(context)
        if config_err:
            return WorkerResult(error=config_err)

        # 2. 收集运行时依赖
        llm_client = context.llm_client
        tool_reg = context.tool_registry
        if not llm_client:
            return WorkerResult(error="LLM client not available")
        if not tool_reg:
            return WorkerResult(error="ToolRegistry not available")

        # 3. 准备 OpenAI 工具定义
        openai_tools = [
            t for t in tool_reg.list_openai_tools() if t["function"]["name"] in self.available_tools
        ]

        # 4. 初始化消息列表（含三层记忆上下文）
        all_messages: list[Message] = [
            Message(role="system", content=self.system_prompt),
        ]
        # L1：插入最近 1 轮对话（避免 prompt 过长导致超时）
        if context.chat_history:
            for h in context.chat_history[-2:]:  # 最近 1 轮 user+assistant
                all_messages.append(Message(role=h["role"], content=h["content"]))
        # L3：注入用户画像 + 检索记忆到 system prompt
        _sys_extra = ""
        if context.user_context:
            _profile = context.user_context.get("profile", "")
            _memories = context.user_context.get("memories", [])
            if _profile:
                _sys_extra += f"\n用户信息：{_profile}"
            if _memories:
                _sys_extra += "\n相关记忆：\n" + "\n".join(f"- {m}" for m in _memories[:5])
        if _sys_extra:
            all_messages[0] = Message(role="system", content=self.system_prompt + _sys_extra)
        # 当前用户问题（始终最后）
        all_messages.append(Message(role="user", content=user_input))

        trace_steps: list[dict] = []
        final_response = ""
        _cumulative_tokens = 0  # ReAct 循环累计 token 消耗

        # 5. ReAct 循环
        for round_idx in range(self.MAX_REACT_ROUNDS):
            try:
                response = await llm_client.chat_with_tools(
                    messages=all_messages,
                    tools=openai_tools,
                )
            except Exception as e:
                return WorkerResult(
                    error=f"LLM call failed: {e}",
                    messages=self._messages_to_dicts(all_messages),
                    trace_steps=trace_steps,
                )

            # 仅累计 completion_tokens（prompt 重复发送不应计入预算）
            usage = response.usage or {}
            round_tokens = usage.get("completion_tokens", 0) or 0
            _cumulative_tokens += round_tokens

            trace_steps.append(
                {
                    "round": round_idx,
                    "type": "llm_call",
                    "tool_calls": bool(response.tool_calls),
                    "finish_reason": response.finish_reason,
                    "output_tokens": round_tokens,
                    "cumulative_output_tokens": _cumulative_tokens,
                }
            )

            # 累计 completion_tokens 超过预算时截断
            if _cumulative_tokens > self.MAX_REACT_TOKENS:
                final_response = "（已超过处理预算，请简化您的问题）"
                break

            # 5a. 无 tool_calls → 最终回复
            if not response.tool_calls:
                final_response = response.content or ""
                break

            # 5b. 有 tool_calls → 添加 assistant 消息并执行工具
            all_messages.append(
                Message(
                    role="assistant",
                    content=response.content,
                    tool_calls=[
                        {
                            "id": tc.id,
                            "type": tc.type,
                            "function": tc.function,
                        }
                        for tc in response.tool_calls
                    ],
                )
            )

            for tc in response.tool_calls:
                fn_info = tc.function or {}
                fn_name = fn_info.get("name", "")
                fn_args = fn_info.get("arguments", "{}")

                # 解析参数
                try:
                    kwargs = json.loads(fn_args) if isinstance(fn_args, str) else fn_args
                except json.JSONDecodeError:
                    kwargs = {}

                # 执行工具（带超时）
                trace_steps.append(
                    {
                        "round": round_idx,
                        "type": "tool_execution",
                        "tool": fn_name,
                        "arguments": kwargs,
                    }
                )

                try:
                    result = await asyncio.wait_for(
                        tool_reg.execute(fn_name, **kwargs),
                        timeout=self.TOOL_TIMEOUT,
                    )
                except asyncio.TimeoutError:
                    result = f"工具 '{fn_name}' 执行超时（{self.TOOL_TIMEOUT}s）"
                except Exception as e:
                    result = f"工具 '{fn_name}' 执行错误: {e}"

                all_messages.append(
                    Message(
                        role="tool",
                        content=str(result),
                        tool_call_id=tc.id,
                    )
                )

                trace_steps.append(
                    {
                        "round": round_idx,
                        "type": "tool_result",
                        "tool": fn_name,
                    }
                )

        else:
            # 循环正常结束（达到 MAX_REACT_ROUNDS 安全阀未 break）
            final_response = final_response or "（已达到处理上限，请重新描述您的问题）"

        return WorkerResult(
            response=final_response,
            messages=self._messages_to_dicts(all_messages),
            trace_steps=trace_steps,
        )

    # ── 内部工具方法 ─────────────────────────────────────

    def _messages_to_dicts(self, messages: list[Message]) -> list[dict]:
        """将 Message 列表转换为可序列化的 dict 列表（用于 WorkerResult.messages）。"""
        result = []
        for m in messages:
            d: dict = {"role": m.role}
            if m.content is not None:
                d["content"] = m.content
            if m.tool_call_id:
                d["tool_call_id"] = m.tool_call_id
            if m.tool_calls:
                d["tool_calls"] = m.tool_calls
            result.append(d)
        return result

    def validate_config(self, context: WorkerContext) -> str | None:
        """验证配置是否满足运行条件。

        默认检查 LLM API key 是否存在。
        子类可覆盖以扩展校验。

        Returns:
            None 表示配置有效，str 表示错误信息。
        """
        api_key = context.config.get("api_key") or context.config.get("LLM_API_KEY")
        if not api_key:
            return "LLM not configured"
        return None
