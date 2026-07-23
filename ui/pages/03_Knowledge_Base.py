"""知识库管理页面 — 上传 / 列表 / 删除 / 搜索测试。

Features:
- 文档上传（md/pdf/docx/txt），前端 10MB 校验
- 文档列表（文件名、大小、上传时间、删除）
- 检索测试区（搜索关键词，查看结果）

手动测试 checklist:
[ ] 页面加载，显示 "📂 知识库为空"
[ ] 上传一个 .md 文件，看到成功提示
[ ] 列表中显示该文件
[ ] 上传同名文件，成功覆盖
[ ] 上传 .exe 文件，报错
[ ] 点击删除，确认后文件消失
[ ] 搜索关键词，看到检索结果
[ ] 关闭 API，显示 "知识库服务不可用"
"""

from __future__ import annotations

import logging

import streamlit as st

from ui.api_client import ApiClient

logger = logging.getLogger(__name__)

# ── 页面配置 ────────────────────────────────────────────
st.set_page_config(page_title="知识库管理", page_icon="📚", layout="wide")

# ── 辅助常量 ────────────────────────────────────────────
_ALLOWED_TYPES = ["md", "pdf", "docx", "txt"]
_MAX_SIZE = 10 * 1024 * 1024  # 10 MB
_KB_BASE = "http://localhost:8000/api"


def _get_client() -> ApiClient:
    """获取/缓存 ApiClient 实例。"""
    if "kb_api_client" not in st.session_state:
        st.session_state.kb_api_client = ApiClient(base_url=_KB_BASE)
    return st.session_state.kb_api_client


# ── 渲染函数 ────────────────────────────────────────────


def _render_upload_area(client: ApiClient) -> None:
    """文档上传区。"""
    st.subheader("📤 上传文档")

    uploaded_file = st.file_uploader(
        "选择要入库的知识库文档",
        type=_ALLOWED_TYPES,
        help=f"支持 {', '.join(_ALLOWED_TYPES)} 格式，单文件不超过 10MB",
    )

    if uploaded_file is None:
        return

    # 前端大小校验
    if uploaded_file.size is not None and uploaded_file.size > _MAX_SIZE:
        st.error(f"❌ 文件过大：{uploaded_file.size / 1024 / 1024:.1f}MB，超过 10MB 限制")
        return

    if st.button("🚀 开始上传", type="primary"):
        with st.spinner("正在处理文档..."):
            result = client.upload_document(uploaded_file)
        if result is None:
            st.error("❌ 上传失败，请检查后端服务是否可用")
        elif result.get("chunk_count", 0) > 0:
            st.success(f"✅ 已入库：{result['filename']} — {result['chunk_count']} chunks")
            st.rerun()
        else:
            # chunk_count = 0 但上传本身成功
            st.warning(f"⚠️ 文件已保存，但未提取到有效内容：{result.get('message', '')}")


def _format_size(size_bytes: int) -> str:
    """可读的文件大小格式。"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / 1024 / 1024:.1f} MB"


def _render_document_list(client: ApiClient) -> None:
    """文档列表及删除操作。"""
    st.subheader("📂 已入库文档")

    docs = client.list_documents()
    if not docs:
        st.info("📂 知识库为空，请上传文档")
        return

    # 转为 DataFrame 用 st.dataframe 展示
    import pandas as pd

    rows = []
    for d in docs:
        rows.append(
            {
                "文件名": d.get("filename", ""),
                "大小": _format_size(d.get("size_bytes", 0)),
                "上传时间": d.get("last_modified", ""),
            }
        )
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)

    # 删除操作 — 每个文件独立删除按钮
    st.markdown("### 删除文档")
    filenames = [d.get("filename", "") for d in docs if d.get("filename")]
    if filenames:
        selected = st.selectbox("选择要删除的文档", filenames, key="delete_select")
        if st.button("🗑️ 删除选中文档", type="secondary"):
            _confirm_delete_document(client, selected)


@st.dialog("确认删除")
def _confirm_delete_document(client: ApiClient, filename: str) -> None:
    """删除确认弹窗。"""
    st.warning(f"确定要删除 **{filename}** 吗？此操作不可撤销。")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("确认删除", type="primary", use_container_width=True):
            ok = client.delete_document(filename)
            if ok:
                st.success(f"已删除：{filename}")
                st.rerun()
            else:
                st.error("删除失败，请检查后端服务")
    with col2:
        if st.button("取消", use_container_width=True):
            st.rerun()


def _render_search_area(client: ApiClient) -> None:
    """搜索测试区。"""
    st.subheader("🔍 搜索测试")

    col1, col2 = st.columns([3, 1])
    with col1:
        query = st.text_input(
            "检索关键词", placeholder="输入搜索关键词...", label_visibility="collapsed"
        )
    with col2:
        top_k = st.number_input(
            "Top-K", min_value=1, max_value=20, value=5, label_visibility="collapsed"
        )

    if not query.strip():
        st.caption("输入关键词后点击搜索，查看知识库检索结果")
        return

    if st.button("🔍 搜索", type="primary"):
        with st.spinner("检索中..."):
            results = client.search_documents(query, top_k=top_k)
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
                    f'<div style="background:#f5f5f5;padding:10px;border-radius:5px;'
                    f'font-size:0.9em">{content}</div>',
                    unsafe_allow_html=True,
                )
                st.divider()


# ── 主页面 ──────────────────────────────────────────────

st.title("📚 知识库管理")
st.markdown("管理 EcoAgent 的知识库文档，支持上传、删除和检索测试。")

client = _get_client()

# 健康检测
if not client.health_check():
    st.error("⚠️ 知识库服务不可用，请确认 FastAPI 后端已启动")
    if st.button("重试连接"):
        st.rerun()
else:
    _render_upload_area(client)
    st.divider()
    _render_document_list(client)
    st.divider()
    _render_search_area(client)
