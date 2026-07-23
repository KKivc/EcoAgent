"""EcoAgent 电商客服 — Streamlit 主对话页面。

Features:
- 消息气泡（用户右对齐、AI 左对齐）
- Markdown 渲染 AI 回复
- Live Dissect（每条 AI 回复下方的推理步骤展开）
- 侧边栏历史对话列表
- 后端健康检测
"""

from __future__ import annotations

import logging

import streamlit as st

from ui.api_client import ApiClient

logger = logging.getLogger(__name__)

# ── 页面配置 ────────────────────────────────────────────
st.set_page_config(
    page_title="EcoAgent 电商客服",
    page_icon="🤖",
    layout="wide",
)

# ── Session State 初始化 ────────────────────────────────
_DEFAULT_API_BASE = "http://localhost:8000/api"


def _init_state() -> None:
    """初始化或恢复 session_state 字段。"""
    if "api_client" not in st.session_state:
        st.session_state.api_client = ApiClient(
            base_url=_DEFAULT_API_BASE,
        )
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "thread_id" not in st.session_state:
        import uuid

        st.session_state.thread_id = uuid.uuid4().hex[:12]
    if "conversations" not in st.session_state:
        st.session_state.conversations = {}  # thread_id → messages list
    if "pending" not in st.session_state:
        st.session_state.pending = False


_init_state()

# ── 辅助函数 ────────────────────────────────────────────


def _render_trace(trace: dict) -> None:
    """渲染 Live Dissect — Agent 推理过程。"""
    with st.expander("🔍 查看推理过程", expanded=False):
        result = trace.get("result", {})
        reasoning_trail = result.get("reasoning_trail") or result.get("working_memory", {}).get(
            "reasoning_trail", []
        )
        worker_results = result.get("worker_results", {})
        routing_decision = result.get("routing_decision", "")

        # 路由信息
        if routing_decision:
            st.markdown(f"**路由决策**: `{routing_decision}`")

        # 推理轨迹步骤
        if reasoning_trail:
            st.markdown("**推理步骤**")
            for step in reasoning_trail:
                step_type = step.get("type", "unknown")
                desc = step.get("description", "")
                inp = step.get("input_summary", "")
                out = step.get("output_summary", "")
                latency = step.get("latency_ms", 0)

                # 根据类型选择图标
                icon = {"routing": "🔵", "execution": "🟢", "synthesis": "🟠"}.get(step_type, "⚪")

                with st.container():
                    cols = st.columns([1, 4, 1])
                    with cols[0]:
                        st.markdown(f"{icon}")
                    with cols[1]:
                        st.markdown(f"**{desc}**")
                        if inp:
                            st.markdown(
                                f'<span style="color:gray;font-size:0.85em">输入: {inp}</span>',
                                unsafe_allow_html=True,
                            )
                        if out:
                            st.markdown(
                                f'<span style="color:gray;font-size:0.85em">输出: {out}</span>',
                                unsafe_allow_html=True,
                            )
                    with cols[2]:
                        st.markdown(
                            f'<span style="color:gray;font-size:0.8em">{latency:.0f}ms</span>',
                            unsafe_allow_html=True,
                        )
                    st.divider()
        else:
            # 降级：从 trace result 展示
            st.markdown("**步骤概述**")
            st.json(
                {
                    k: str(v)[:200]
                    for k, v in result.items()
                    if k in ("routing_decision", "current_phase", "_final_response")
                }
            )

        # Worker 执行详情
        if worker_results:
            st.markdown("**Worker 执行**")
            for worker_name, w_result in worker_results.items():
                with st.expander(f"Worker: {worker_name}", expanded=False):
                    w_resp = w_result.get("response", "")
                    w_error = w_result.get("error")
                    w_steps = w_result.get("trace_steps", [])

                    if w_resp:
                        st.code(w_resp[:500], language="text")
                    if w_error:
                        st.error(f"错误: {w_error}")
                    if w_steps:
                        st.markdown("**工具调用**")
                        for s in w_steps:
                            st.json(s)


def _switch_conversation(thread_id: str) -> None:
    """切换到指定 thread_id 的对话。"""
    # 保存当前对话
    if st.session_state.thread_id and st.session_state.messages:
        st.session_state.conversations[st.session_state.thread_id] = st.session_state.messages
    # 加载目标对话
    st.session_state.thread_id = thread_id
    st.session_state.messages = st.session_state.conversations.get(thread_id, [])
    st.rerun()


def _new_conversation() -> None:
    """新建对话。"""
    import uuid

    # 保存当前
    if st.session_state.thread_id and st.session_state.messages:
        st.session_state.conversations[st.session_state.thread_id] = st.session_state.messages
    # 创建新对话
    st.session_state.thread_id = uuid.uuid4().hex[:12]
    st.session_state.messages = []
    st.rerun()


def _clean_message(msg: dict) -> str:
    """安全提取消息内容。"""
    content = msg.get("content", "")
    return content if isinstance(content, str) else str(content or "")


# ── 侧边栏 ──────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🤖 EcoAgent")
    st.markdown("---")

    if st.button("➕ 新建对话", use_container_width=True, type="primary"):
        _new_conversation()

    st.markdown("### 对话历史")
    if st.session_state.conversations:
        for tid in reversed(list(st.session_state.conversations.keys())):
            msgs = st.session_state.conversations[tid]
            preview = ""
            if msgs:
                first_user_msg = next((m for m in msgs if m.get("role") == "user"), None)
                if first_user_msg:
                    preview = _clean_message(first_user_msg)[:30]
            label = f"💬 {preview}" if preview else f"🗂 {tid[:8]}..."
            is_active = tid == st.session_state.thread_id
            if st.button(
                label,
                key=f"conv_{tid}",
                use_container_width=True,
                disabled=is_active,
                type="secondary" if not is_active else "primary",
            ):
                _switch_conversation(tid)
    else:
        st.caption("暂无历史对话")

    st.markdown("---")
    st.caption(f"当前 ID: `{st.session_state.thread_id[:12]}...`")

# ── 健康检测 ────────────────────────────────────────────
if not st.session_state.api_client.health_check():
    st.error("⚠️ 后端服务未连接，请确认 FastAPI 已启动")
    if st.button("重试连接"):
        st.rerun()

# ── 消息区域 ────────────────────────────────────────────
st.title("💬 EcoAgent 电商客服")

# 已有消息渲染
for idx, msg in enumerate(st.session_state.messages):
    role = msg.get("role", "user")
    content = _clean_message(msg)

    with st.chat_message(role):
        st.markdown(content, unsafe_allow_html=False)
        # 拷贝按钮（代码块中文本已可选中复制，不需要额外 UI）

        # Live Dissect: AI 回复下方展开推理过程
        if role == "assistant" and msg.get("trace"):
            _render_trace(msg["trace"])


# ── 输入区域 ────────────────────────────────────────────


def _send_message() -> None:
    """处理消息发送（由 chat_input 回调触发）。"""
    prompt = st.session_state.get("_input_key", "")
    if not prompt or st.session_state.get("pending"):
        return

    # 清空输入标记
    st.session_state["_input_key"] = ""

    # 添加用户消息到本地
    user_msg = {"role": "user", "content": prompt}
    st.session_state.messages.append(user_msg)
    st.session_state.pending = True

    # 调用 API
    try:
        import asyncio

        client: ApiClient = st.session_state.api_client
        thread_id: str = st.session_state.thread_id

        result = asyncio.run(client.chat(message=prompt, thread_id=thread_id))

        if result is None:
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": "❌ 请求失败，请检查后端服务是否正常运行。",
                    "trace": None,
                }
            )
            st.session_state.pending = False
            st.rerun()
            return

        response = result.get("response", "")
        if response:
            # 获取 trace
            trace = asyncio.run(client.get_trace(thread_id))

            ai_msg = {
                "role": "assistant",
                "content": response,
                "trace": trace,
            }
            st.session_state.messages.append(ai_msg)

        # 保存到对话历史
        st.session_state.conversations[thread_id] = st.session_state.messages
    except Exception as e:
        logger.error("chat request failed", exc_info=True)
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": f"❌ 发生错误: {e}",
                "trace": None,
            }
        )
    finally:
        st.session_state.pending = False
        st.rerun()


# chat_input 放在最底部
prompt = st.chat_input(
    "请输入您的问题...",
    key="_input_key",
    disabled=st.session_state.get("pending", False),
    on_submit=_send_message,
)

# 发送中 spinner
if st.session_state.get("pending"):
    with st.chat_message("assistant"):
        st.markdown("🤔 **思考中...**")
