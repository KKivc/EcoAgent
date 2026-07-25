"""知识库管理页面 — 上传 / 列表 / 删除 / 搜索测试。

Features:
- 文档上传（md/pdf/docx/txt），前端 15MB 校验
- 文档列表（文件名、大小、状态、内联删除）
- 并行状态查询（asyncio.gather 替代 N+1）
- 搜索测试区（Enter 提交）
- 独立加载状态区域
"""

from __future__ import annotations

import asyncio
import logging

import pandas as pd
import streamlit as st

from ui.api_client import ApiClient
from ui.utils import load_css

logger = logging.getLogger(__name__)

# ── 页面配置 ────────────────────────────────────────────
st.set_page_config(page_title="知识库管理", page_icon="📚", layout="wide")
load_css()

# ── 辅助常量 ────────────────────────────────────────────
_ALLOWED_TYPES = ["md", "pdf", "docx", "txt"]
_MAX_SIZE = 15 * 1024 * 1024  # 15 MB
_KB_BASE = "http://localhost:8000/api"

_STATUS_ICONS = {
    "pending": "⏳",
    "queued": "⏳",
    "parsing": "📖",
    "chunking": "✂️",
    "embedding": "🧠",
    "extracting": "🔗",
    "complete": "✅",
    "failed": "❌",
    "unknown": "❓",
}


def _get_client() -> ApiClient:
    if "kb_api_client" not in st.session_state:
        st.session_state.kb_api_client = ApiClient(base_url=_KB_BASE)
    return st.session_state.kb_api_client


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / 1024 / 1024:.1f} MB"


def _format_timestamp(ts: str) -> str:
    """缩短 ISO 时间戳为可读格式。"""
    if not ts:
        return "-"
    try:
        from datetime import datetime

        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return ts[:16]


# ── 健康检测 ────────────────────────────────────────────


def _health_check(client: ApiClient) -> bool:
    if "_kb_health_cache" not in st.session_state:
        st.session_state._kb_health_cache = client.health_check()
    return st.session_state._kb_health_cache


def _invalidate_health() -> None:
    st.session_state.pop("_kb_health_cache", None)


# ── 上传区域 ────────────────────────────────────────────


def _render_upload_area(client: ApiClient) -> None:
    """文档上传区 — 支持多文件选择 + 逐个上传。"""
    st.subheader("📤 上传文档")

    uploaded_files = st.file_uploader(
        "选择要入库的知识库文档（可多选）",
        type=_ALLOWED_TYPES,
        accept_multiple_files=True,
        help=f"支持 {', '.join(_ALLOWED_TYPES)} 格式，单文件不超过 15MB",
    )

    if not uploaded_files:
        st.caption("支持多文件同时选择")
        return

    # 显示已选文件列表
    st.markdown(f"已选 **{len(uploaded_files)}** 个文件")
    for f in uploaded_files:
        size_ok = (f.size or 0) <= _MAX_SIZE
        icon = "✅" if size_ok else "❌"
        st.text(f"{icon} {f.name} ({_format_size(f.size or 0)})")

    if st.button("🚀 开始上传", type="primary", use_container_width=True):
        ok_count = 0
        dup_count = 0
        fail_count = 0
        for f in uploaded_files:
            if (f.size or 0) > _MAX_SIZE:
                fail_count += 1
                continue
            with st.status(f"📄 正在处理 {f.name}…", expanded=True) as _:
                result = asyncio.run(client.upload_document(f))
            if result is None:
                fail_count += 1
            elif "跳过重复" in result.get("message", ""):
                dup_count += 1
            else:
                ok_count += 1

        if ok_count > 0:
            st.success(f"✅ {ok_count} 个文件上传成功，正在后台入库")
        if dup_count > 0:
            st.info(f"⏭️ {dup_count} 个文件跳过（内容与已有文档重复）")
        if fail_count > 0:
            st.error(f"❌ {fail_count} 个文件上传失败")
        st.session_state.pop("_kb_docs_cache", None)
        st.rerun()


# ── 文档列表 + 删除 ────────────────────────────────────


def _fetch_docs_with_status(client: ApiClient) -> list[dict]:
    """批量获取文档列表和状态（并行的 N+1）。"""
    cache = st.session_state.get("_kb_docs_cache")
    if cache is not None:
        return cache

    docs = asyncio.run(client.list_documents())
    if not docs:
        st.session_state["_kb_docs_cache"] = []
        return []

    # 并行查询状态
    async def _fetch_all() -> list[dict]:
        tasks = []
        for d in docs:
            fname = d.get("filename", "")
            tasks.append(client.get_document_status(fname))
        results = await asyncio.gather(*tasks)
        enriched = []
        for d, status_data in zip(docs, results):
            status = status_data.get("status", "unknown") if status_data else "unknown"
            enriched.append({**d, "_status": status})
        return enriched

    enriched = asyncio.run(_fetch_all())
    st.session_state["_kb_docs_cache"] = enriched
    return enriched


def _delete_document(client: ApiClient, filename: str) -> bool:
    ok = asyncio.run(client.delete_document(filename))
    if ok:
        st.session_state.pop("_kb_docs_cache", None)
    else:
        st.error("❌ 删除失败，请检查后端服务")
    return ok


def _render_document_list(client: ApiClient) -> None:
    """文档列表 — 表格展示 + 行内删除按钮。"""
    st.subheader("📂 已入库文档")

    # 刷新和删除缓存控制
    toolbar_cols = st.columns([1, 1])
    with toolbar_cols[0]:
        show_refresh = st.button("🔄 刷新列表", key="refresh_kb", type="secondary")
    with toolbar_cols[1]:
        pass  # 预留占位

    if show_refresh:
        st.session_state.pop("_kb_docs_cache", None)
        st.rerun()

    with st.spinner("加载文档列表…"):
        docs = _fetch_docs_with_status(client)

    if not docs:
        st.info("📂 知识库为空，请上传文档")
        return

    # 构建展示 DataFrame
    rows = []
    for d in docs:
        fname = d.get("filename", "")
        icon = _STATUS_ICONS.get(d.get("_status", "unknown"), "❓")
        rows.append(
            {
                "文件名": fname,
                "大小": _format_size(d.get("size_bytes", 0)),
                "上传时间": _format_timestamp(d.get("last_modified", "")),
                "状态": f"{icon} {d.get('_status', 'unknown')}",
                "_filename": fname,  # 隐藏列用于删除操作
            }
        )

    df = pd.DataFrame(rows)
    st.dataframe(
        df.drop(columns=["_filename"]),
        column_config={
            "文件名": st.column_config.TextColumn("文件名", width="large"),
            "大小": st.column_config.TextColumn("大小", width="small"),
            "上传时间": st.column_config.TextColumn("上传时间", width="medium"),
            "状态": st.column_config.TextColumn("状态", width="medium"),
        },
        hide_index=True,
        width="stretch",
    )

    # ── 删除区域 — 下拉选择 + 按钮（内联删除保留此模式但更紧凑） ──
    st.markdown("---")
    del_cols = st.columns([3, 1, 1])
    with del_cols[0]:
        filenames = [d.get("filename", "") for d in docs if d.get("filename")]
        selected = st.selectbox(
            "选择要删除的文档",
            filenames,
            key="kb_delete_select",
            label_visibility="collapsed",
            placeholder="选择要删除的文档…",
        )
    with del_cols[1]:
        if st.button("🗑️ 删除", type="secondary", use_container_width=True):
            _confirm_delete_dialog(client, selected)


@st.dialog("确认删除")
def _confirm_delete_dialog(client: ApiClient, filename: str) -> None:
    """删除确认弹窗。"""
    st.warning(f"确定要删除 **{filename}** 吗？此操作不可撤销。")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("确认删除", type="primary", use_container_width=True):
            _delete_document(client, filename)
            st.rerun()
    with col2:
        if st.button("取消", use_container_width=True):
            st.rerun()


# ── 搜索测试区 ──────────────────────────────────────────


def _render_search_area(client: ApiClient) -> None:
    """搜索测试区 — 使用 form 支持 Enter 提交。"""
    st.subheader("🔍 搜索测试")

    with st.form("kb_search_form", clear_on_submit=False, border=False):
        cols = st.columns([4, 1])
        with cols[0]:
            query = st.text_input(
                "搜索关键词",
                placeholder="输入关键词后按 Enter 搜索…",
                label_visibility="collapsed",
            )
        with cols[1]:
            top_k = st.number_input(
                "结果数",
                min_value=1,
                max_value=20,
                value=5,
                label_visibility="collapsed",
            )

        submitted = st.form_submit_button("🔍 搜索", type="primary", use_container_width=True)

    if not query or not submitted:
        st.caption("输入关键词后按 Enter 或点击搜索按钮")
        return

    with st.spinner("检索中…"):
        results = asyncio.run(client.search_documents(query.strip(), top_k=top_k))

    if not results:
        st.info("未检索到相关结果")
        return

    st.markdown(f"**共找到 {len(results)} 条结果**")
    for i, r in enumerate(results, 1):
        content = r.get("content", "")
        score = r.get("score", 0.0)
        source = r.get("source", "")
        with st.container():
            st.markdown(f"**结果 #{i}** (score: `{score:.4f}`)")
            if source:
                st.caption(f"来源: {source}")
            st.markdown(
                f'<div style="background:#f5f5f5;padding:10px;border-radius:8px;'
                f'font-size:0.9em;border-left:3px solid #FF4B4B;">{content}</div>',
                unsafe_allow_html=True,
            )
            st.divider()


# ── 系统诊断 ────────────────────────────────────────────


def _render_diagnostics(client: ApiClient) -> None:
    """系统诊断区域。"""
    with st.expander("🔧 系统诊断", expanded=False):
        if st.button("运行诊断", type="secondary"):
            with st.spinner("诊断中…"):
                resp = asyncio.run(client._async_client.get("/kb/diagnose"))
                diag = resp.json()
            st.json(diag)
            if not diag.get("embedding_enabled"):
                st.error("❌ Embedding 服务未启用 — 检查 SILICONFLOW_API_KEY 是否设置")
            if not diag.get("redis_available"):
                st.warning("⚠️ Redis 未连接 — 入库走同步模式（上传会等待）")
            if diag.get("upload_dir_files", 0) > 0 and diag.get("vector_store_docs", 0) == 0:
                st.warning(
                    f"⚠️ data/uploads/ 有 {diag['upload_dir_files']} 个文件，"
                    "但向量存储为空 — 文档尚未入库"
                )


# ── 主页面 ──────────────────────────────────────────────

st.title("📚 知识库管理")
st.markdown("管理 EcoAgent 的知识库文档，支持上传、删除和检索测试。")

client = _get_client()

# 健康检测（缓存）
if not _health_check(client):
    st.error("⚠️ 知识库服务不可用，请确认 FastAPI 后端已启动")
    if st.button("重试连接"):
        _invalidate_health()
        st.rerun()
else:
    _render_upload_area(client)
    st.divider()
    _render_document_list(client)
    st.divider()
    _render_search_area(client)
    st.divider()
    _render_diagnostics(client)
