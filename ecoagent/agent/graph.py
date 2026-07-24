"""Supervisor 图构建 — build_supervisor_graph"""

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Optional

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph

from ecoagent.agent.state import SupervisorState
from ecoagent.agent.supervisor import supervisor_routing_node
from ecoagent.infra.llm import LLMClient, Message
from ecoagent.infra.prompts import GENERAL_PROMPT

logger = logging.getLogger(__name__)

# 后台任务引用集 — 防止 fire-and-forget 的 asyncio.Task 被 GC 回收
_background_tasks: set[asyncio.Task] = set()


def _now_ms() -> float:
    """返回当前 monotonic 时间（毫秒），用于推理轨迹时长计算。"""
    return time.monotonic() * 1000


# ── 条件路由工厂 ───────────────────────────────────


def _make_decide_next(worker_names: set[str]):
    """创建 supervisor_routing 后的条件路由函数。

    当 graph 无 Worker 节点时，所有业务意图直接走 synthesize。
    当 confidence 低于阈值（0.6）时，业务意图降级为 synthesize 而非派发 Worker。
    """

    def _decide_next(state: SupervisorState) -> str:
        decision = state.get("routing_decision", "general")
        plan = state.get("plan") or []
        phase = state.get("current_phase", "routing")

        # 读取置信度
        wm = state.get("working_memory") or {}
        intent = wm.get("intent") or {}
        confidence = intent.get("confidence", 0.5)

        if phase == "synthesizing":
            return "synthesize"

        if decision == "general":
            return "synthesize"

        # 低置信度：不派发 Worker，走 synthesize 让 LLM 自然回复
        if decision in ("product", "order", "policy", "mixed") and confidence < 0.4:
            logger.info(
                "Routing %s with confidence %.2f < 0.4 → skip Workers",
                decision,
                confidence,
            )
            return "synthesize"

        if decision in worker_names:
            return f"execute_{decision}"

        if decision == "mixed" and plan:
            if not worker_names:
                return "synthesize"
            return "plan_dispatch"

        return "synthesize"

    return _decide_next


def _make_decide_dispatch(worker_names: set[str]):
    """创建 plan_dispatch 后的条件路由函数。"""

    def _decide_dispatch(state: SupervisorState) -> str:
        decision = state.get("routing_decision", "general")
        phase = state.get("current_phase", "routing")

        if phase == "synthesizing" or decision == "general":
            return "synthesize"

        if decision in worker_names:
            return f"execute_{decision}"

        return "synthesize"

    return _decide_dispatch


def _make_should_continue(worker_names: set[str]):
    """创建 Worker 执行后的条件路由函数。

    plan 有剩余 → plan_dispatch（如 Worker 已注册），否则 → synthesize。
    """

    def _should_continue(state: SupervisorState) -> str:
        plan = state.get("plan") or []
        times = state.get("times", 0)

        if times >= 10:
            return "synthesize"

        if plan and worker_names:
            return "plan_dispatch"

        return "synthesize"

    return _should_continue


# ── 图 Node 函数 ─────────────────────────────────────


def _make_worker_nodes(
    worker_registry: dict[str, Any] | None,
) -> dict[str, Any]:
    """为注册表中每个 Worker 创建 execute_<name> 节点。

    Args:
        worker_registry: Worker 名称 → 实例的映射。

    Returns:
        {节点名称: async node function} 字典。
    """
    if not worker_registry:
        return {}

    from ecoagent.agent.agents.base import WorkerContext

    nodes: dict[str, Any] = {}
    for name, worker in worker_registry.items():

        async def _execute(
            state: SupervisorState,
            config: Optional[RunnableConfig] = None,
            _worker=worker,
            _name=name,
        ) -> dict[str, Any]:
            """执行单个 Worker 并记录结果。

            运行时依赖（_llm_client、tool_registry 等）从 config 读取，
            不保存在 checkpoint 状态中。
            """
            # 提取最后一条用户消息
            messages = state.get("messages", [])
            user_input = ""
            for m in reversed(messages):
                if hasattr(m, "type") and m.type == "human":
                    user_input = m.content or ""
                    break
            # 从 messages 提取上一轮对话作为轻量上下文（最后一段 user+ai 对）
            _prev_pair: list[str] = []
            for m in reversed(messages):
                role = getattr(m, "type", "")
                content = (m.content or "").strip() if hasattr(m, "content") else ""
                if not content:
                    continue
                if role == "ai" and len(_prev_pair) < 2:
                    _prev_pair.insert(0, f"助手：{content[:200]}")
                elif role == "human" and content != user_input and len(_prev_pair) < 2:
                    _prev_pair.insert(0, f"用户：{content[:100]}")
                if len(_prev_pair) >= 2:
                    break
            if _prev_pair and user_input:
                ctx = "；".join(_prev_pair)
                user_input = f"{user_input}\n\n（上一轮对话：{ctx}）"

            cfg_extra = (config or {}).get("configurable", {})

            # 构造三层记忆上下文传给 Worker
            _wm = state.get("working_memory") or {}
            _injected = _wm.get("injected_context") or {}

            context = WorkerContext(
                config=cfg_extra.get("_config", {}),
                llm_client=cfg_extra.get("_llm_client"),
                tool_registry=cfg_extra.get("_tool_registry"),
                db_session=cfg_extra.get("_db_session"),
                chat_history=[
                    {
                        "role": "user" if getattr(m, "type", "") == "human" else "assistant",
                        "content": m.content or "",
                    }
                    for m in messages
                    if hasattr(m, "type")
                    and getattr(m, "type", "") in ("human", "ai")
                    and m.content
                ],
                user_context=_injected if _injected else None,
            )

            _t0 = time.monotonic()
            result = await _worker.process(user_input, context)
            _exec_ms = (time.monotonic() - _t0) * 1000

            return {
                "worker_results": {
                    _name: {
                        "response": result.response,
                        "error": result.error,
                        "trace_steps": result.trace_steps,
                    }
                },
                "working_memory": {
                    "execution": {
                        "phase": "executing",
                        "current_worker": _name,
                        "worker_input": user_input,
                        "errors": [result.error] if result.error else [],
                    },
                    "_node_timing": {f"execute_{_name}_ms": _exec_ms},
                },
            }

        nodes[f"execute_{name}"] = _execute
    return nodes


async def _synthesize(
    state: SupervisorState,
    llm_client: Optional[LLMClient] = None,
    config: Optional[RunnableConfig] = None,
) -> dict[str, Any]:
    """合成节点 — 整合 Worker 结果生成最终回复。"""
    _t0 = time.monotonic()
    worker_results = state.get("worker_results", {})

    import sys

    sys.stderr.write(
        f"[DIAG] Synthesize: worker_results_keys={list(worker_results.keys())} "
        f"phase={state.get('current_phase')} routing={state.get('routing_decision')}\n"
    )
    sys.stderr.flush()

    valid = {
        name: info
        for name, info in worker_results.items()
        if isinstance(info, dict) and info.get("response")
    }
    errors = {
        name: info["error"]
        for name, info in worker_results.items()
        if isinstance(info, dict) and info.get("error")
    }

    if not valid and errors:
        response_text = "非常抱歉，系统暂时无法处理您的问题，请稍后重试。"
    elif valid and errors:
        parts = []
        for name, info in valid.items():
            parts.append(info["response"])
        error_names = "、".join(errors.keys())
        parts.append(f"另外，{error_names}暂时无法获取，请稍后再试。")
        response_text = "\n\n".join(parts)
    elif valid:
        if llm_client and len(valid) > 1:
            response_text = await _llm_synthesize(worker_results, state, llm_client)
        else:
            single = next(iter(valid.values()))
            response_text = single.get("response", "") or "(暂未获取到相关信息)"
    else:
        # general 意图：无 Worker 被调度，LLM 根据对话历史自然回复
        if llm_client:
            messages = state.get("messages", [])
            recent = messages[-3:] if len(messages) > 3 else messages
            contexts = []
            for m in recent:
                role = getattr(m, "type", "unknown")
                content = m.content or "" if hasattr(m, "content") else ""
                if content:
                    contexts.append(f"{role}: {content}")
            chat_history = "\n".join(contexts) if contexts else "(无历史)"
            prompt = GENERAL_PROMPT.replace("{chat_history}", chat_history)
            try:
                msg = Message(role="user", content=prompt)
                response = await llm_client.chat(messages=[msg])
                response_text = response.content or ""
            except Exception:
                response_text = "您好！请问有什么可以帮您的？"
        else:
            response_text = ""

    _synth_ms = (time.monotonic() - _t0) * 1000

    # ── 构建推理轨迹 ──
    wm = state.get("working_memory") or {}
    node_timing = wm.get("_node_timing", {}) or {}
    trail = _build_reasoning_trail(
        state, response_text, worker_results, valid, errors, node_timing, _synth_ms
    )

    # ── 保存对话到 L1（通过 MemoryTool，await 等待） ──
    await _save_conversation(state, response_text, config)

    # ── 触发蒸馏：将对话异步蒸馏到 L3（fire-and-forget，不阻塞响应） ──
    _trigger_distillation(state, response_text, config)

    return {
        "current_phase": "done",
        "_final_response": response_text,
        "working_memory": {
            "reasoning_trail": trail,
            "_node_timing": {**node_timing, "synthesis_ms": _synth_ms},
        },
    }


def _build_reasoning_trail(
    state: SupervisorState,
    response_text: str,
    worker_results: dict,
    valid_workers: dict[str, dict],
    failed_workers: dict[str, str],
    node_timing: dict | None = None,
    synthesis_ms: float = 0.0,
) -> list[dict[str, Any]]:
    """从 state 构建推理轨迹列表，使用 _node_timing 中的真实耗时。"""
    now = datetime.now(timezone.utc).isoformat()
    wm = state.get("working_memory") or {}
    intent = wm.get("intent", {}) or {}
    execution = wm.get("execution", {}) or {}
    timing = node_timing or {}
    trail: list[dict[str, Any]] = []

    # Step 1: 路由
    original_query = intent.get("original_query", "")
    if intent.get("label"):
        trail.append(
            {
                "type": "routing",
                "description": f"意图路由：{intent['label']}",
                "input_summary": original_query or "(无查询)",
                "output_summary": f"路由决策：{intent['label']}（置信度 {intent.get('confidence', 'N/A')}）",
                "latency_ms": timing.get("routing_ms", 0.0),
                "timestamp": now,
            }
        )

    # Step 2: Worker 执行
    for name, info in worker_results.items():
        if not isinstance(info, dict):
            continue
        err = info.get("error")
        resp = info.get("response", "")
        trace = info.get("trace_steps", [])
        worker_key = f"execute_{name}_ms"
        trail.append(
            {
                "type": "execution",
                "description": f"Worker 执行：{name}" + ("（失败）" if err else ""),
                "input_summary": execution.get("worker_input", original_query) or "(无输入)",
                "output_summary": err or (resp[:200] + "…" if len(resp) > 200 else resp),
                "latency_ms": timing.get(worker_key, 0.0),
                "timestamp": now,
            }
        )
        # Step 2b: Worker 内部工具调用
        for step in trace:
            if isinstance(step, dict) and step.get("type") == "tool_execution":
                trail.append(
                    {
                        "type": "tool_call",
                        "description": f"工具调用：{step.get('tool', 'unknown')}",
                        "input_summary": str(step.get("arguments", {}))[:200],
                        "output_summary": "(参见执行结果)",
                        "latency_ms": step.get("latency_ms", 0.0),
                        "timestamp": now,
                    }
                )

    # Step 3: 合成
    trail.append(
        {
            "type": "synthesis",
            "description": "回复合成",
            "input_summary": f"从 {len(valid_workers)} 个 Worker 结果合成回复"
            + (f"，{len(failed_workers)} 个失败" if failed_workers else ""),
            "output_summary": response_text[:200] + "…"
            if len(response_text) > 200
            else response_text,
            "latency_ms": synthesis_ms,
            "timestamp": now,
        }
    )

    return trail


async def _save_conversation(
    state: SupervisorState,
    response_text: str,
    config: Optional[RunnableConfig] = None,
) -> None:
    """将本轮对话保存到 L1（通过 MemoryTool.save_message）并等待完成。

    L1 写入（Redis）是快速操作，直接 await 不阻塞主流程。
    无 MemoryTool 或 thread_id 时静默跳过。
    """
    cfg_extra = (config or {}).get("configurable", {})
    memory_tool = cfg_extra.get("_memory_tool")
    if memory_tool is None:
        return

    thread_id = cfg_extra.get("thread_id", "")
    if not thread_id:
        return

    try:
        # 从 state.messages 提取最后一条用户消息
        user_content = ""
        for m in reversed(state.get("messages", [])):
            if hasattr(m, "type") and m.type == "human":
                user_content = m.content or ""
                break

        if user_content:
            await memory_tool.save_message(thread_id, "user", user_content)
        if response_text:
            await memory_tool.save_message(thread_id, "assistant", response_text)
    except Exception:
        logger.warning("save_conversation: failed to save messages", exc_info=True)


def _trigger_distillation(
    state: SupervisorState,
    response_text: str,
    config: Optional[RunnableConfig] = None,
) -> None:
    """触发后台蒸馏：将本轮对话异步蒸馏到 L3（ChromaDB + BM25）。

    蒸馏调用 LLM，是慢操作，使用 fire-and-forget 模式不阻塞响应。
    Task 引用保存在 _background_tasks 中防止 GC 回收。
    """
    cfg_extra = (config or {}).get("configurable", {})
    distiller = cfg_extra.get("_distiller")
    if distiller is None:
        return

    thread_id = cfg_extra.get("thread_id", "")
    if not thread_id:
        return

    # 读取用户 ID（用于 ChromaDB user_id 过滤和画像合并）
    user_id = cfg_extra.get("_user_id", 1)

    # 提取最后一条用户消息
    user_content = ""
    for m in reversed(state.get("messages", [])):
        if hasattr(m, "type") and m.type == "human":
            user_content = m.content or ""
            break

    if not user_content or not response_text:
        return

    task = asyncio.create_task(
        distiller.distill_one_turn(
            thread_id=thread_id,
            user_msg=user_content,
            assistant_msg=response_text,
            user_id=user_id,
        )
    )
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def _llm_synthesize(
    worker_results: dict,
    state: SupervisorState,
    llm_client: LLMClient,
) -> str:
    """使用 LLM 合成多 Worker 回复。"""
    from ecoagent.infra.prompts import SYNTHESIZE_PROMPT

    result_lines = []
    for name, info in worker_results.items():
        if isinstance(info, dict):
            resp = info.get("response", "")
            err = info.get("error")
            if err:
                result_lines.append(f'"{name}": "（{err}）"')
            else:
                result_lines.append(f'"{name}": "{resp}"')
        else:
            result_lines.append(f'"{name}": "{info}"')

    result_json = "{\n  " + ",\n  ".join(result_lines) + "\n}"
    prompt = SYNTHESIZE_PROMPT + "\n\nWorker 结果：\n" + result_json

    try:
        msg = Message(role="user", content=prompt)
        response = await llm_client.chat(messages=[msg])
        return response.content or ""
    except Exception:
        parts = []
        for name, info in worker_results.items():
            if isinstance(info, dict) and info.get("response"):
                parts.append(info["response"])
        return "\n\n".join(parts) if parts else ""


async def _plan_dispatch(state: SupervisorState) -> dict[str, Any]:
    """
    Plan Dispatch 节点 — 从 plan 队列弹出下一个 Worker。
    触发条件：路由后首次走 ，routing_decision == "mixed" 且 plan 非空
    触发条件：Worker 执行完了，检查 plan 队列发现还有剩余
    """
    plan = state.get("plan") or []

    if not plan:
        return {"current_phase": "synthesizing"}

    next_worker = plan[0]
    remaining = plan[1:] if len(plan) > 1 else None

    return {
        "routing_decision": next_worker,
        "plan": remaining,
        "current_phase": "executing",
        "times": state.get("times", 0) + 1,
    }


async def _extract_entities(
    state: SupervisorState,
    config: Optional[RunnableConfig] = None,
) -> dict[str, Any]:
    """实体提取节点 — 从 MemoryTool 加载用户画像和检索记忆，注入上下文。

    该节点在 supervisor_routing 之前运行：
    1. 从 config 获取 MemoryTool 实例
    2. 调用 get_user_profile 获取用户画像
    3. 调用 recall 检索与该轮查询相关的长期记忆
    4. 将结果写入 working_memory.injected_context
    """
    cfg_extra = (config or {}).get("configurable", {})
    memory_tool = cfg_extra.get("_memory_tool")
    if memory_tool is None:
        return {}

    # 从 config 读取用户 ID（默认 1，由 chat_handler 传入）
    user_id = cfg_extra.get("_user_id", 1)

    # 获取用户画像
    profile = None
    try:
        profile = await memory_tool.get_user_profile(user_id)
    except Exception:
        pass

    # 获取最后一条用户消息作为查询
    messages = state.get("messages", [])
    query = ""
    for m in reversed(messages):
        if hasattr(m, "type") and m.type == "human":
            query = m.content or ""
            break

    # 检索相关记忆（传入 user_id 确保多用户隔离）
    memories: list[str] = []
    if query:
        try:
            hits = await memory_tool.recall(
                cfg_extra.get("thread_id", ""),
                query,
                top_k=3,
                user_id=user_id,
            )
            memories = [h["content"] for h in hits]
        except Exception:
            pass

    return {
        "working_memory": {
            "injected_context": {
                "profile": profile or "",
                "memories": memories,
            }
        },
    }


# ── 图构建 ───────────────────────────────────────────


def build_supervisor_graph(
    llm_client: LLMClient | None = None,
    checkpointer: Any = None,
    worker_registry: Any = None,
) -> StateGraph:
    """构建并编译 Supervisor 图。

    Args:
        llm_client: LLM 客户端（用于路由和合成）。
        checkpointer: LangGraph Checkpointer（可选，Task 3.5）。
        worker_registry: Worker 注册表（可选）。

    Returns:
        编译后的 CompiledStateGraph。
    """
    builder = StateGraph(SupervisorState)

    # ── 获取已注册 Worker 名称 ──
    worker_names: set[str] = set()
    if worker_registry:
        worker_names = set(worker_registry.keys())

    # ── 核心节点 ──
    builder.add_node("supervisor_routing", supervisor_routing_node(llm_client))
    builder.add_node("extract_entities", _extract_entities)

    # plan_dispatch 仅在有 Worker 时添加
    if worker_names:
        builder.add_node("plan_dispatch", _plan_dispatch)

    # ── Worker 节点（动态生成） ──
    worker_nodes = _make_worker_nodes(worker_registry)
    for node_name, node_fn in worker_nodes.items():
        builder.add_node(node_name, node_fn)

    # ── 合成节点 ──
    if llm_client:

        async def _synthesize_with_llm(
            state: SupervisorState,
            config: Optional[RunnableConfig] = None,
        ) -> dict[str, Any]:
            return await _synthesize(state, llm_client=llm_client, config=config)

        builder.add_node("synthesize", _synthesize_with_llm)
    else:
        builder.add_node("synthesize", _synthesize)

    # ── 无 Worker 时跳过 LLM 路由，省一次 LLM 调用 ──
    if not worker_names:
        builder.set_entry_point("extract_entities")
        builder.add_edge("extract_entities", "synthesize")
    else:
        builder.set_entry_point("extract_entities")
        builder.add_edge("extract_entities", "supervisor_routing")

    # ── 条件边工厂 ──
    decide_next = _make_decide_next(worker_names)
    decide_dispatch = _make_decide_dispatch(worker_names)
    should_continue = _make_should_continue(worker_names)

    # ── 边：supervisor_routing → 条件路由 ──
    routing_targets: dict[str, str] = {"synthesize": "synthesize"}
    if worker_names:
        routing_targets["plan_dispatch"] = "plan_dispatch"
        for name in worker_nodes:
            routing_targets[name] = name
    builder.add_conditional_edges("supervisor_routing", decide_next, routing_targets)

    # ── 边：plan_dispatch → 条件路由 ──
    if worker_names:
        dispatch_targets: dict[str, str] = {"synthesize": "synthesize"}
        for name in worker_nodes:
            dispatch_targets[name] = name
        builder.add_conditional_edges("plan_dispatch", decide_dispatch, dispatch_targets)

        # ── 边：execute_<name> → 条件路由 ──
        cont_targets: dict[str, str] = {"synthesize": "synthesize"}
        if worker_names:
            cont_targets["plan_dispatch"] = "plan_dispatch"
        for node_name in worker_nodes:
            builder.add_conditional_edges(node_name, should_continue, cont_targets)

    # ── synthesize → END ──
    builder.add_edge("synthesize", END)

    return builder.compile(checkpointer=checkpointer)
