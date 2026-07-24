"""EcoAgent UI 工具函数 — 样式注入、剪贴板、通用渲染。

在 Streamlit 中，CSS 通过 ``st.markdown`` + ``unsafe_allow_html`` 注入，
HTML 按钮通过 JavaScript 实现剪贴板操作。
"""

from __future__ import annotations

import logging
from pathlib import Path

import streamlit as st

logger = logging.getLogger(__name__)


def load_css() -> None:
    """读取 style.css 并通过 st.markdown 注入。"""
    css_path = Path(__file__).resolve().parent / "style.css"
    if not css_path.exists():
        logger.warning("style.css not found at %s", css_path)
        return
    css_content = css_path.read_text(encoding="utf-8")
    st.markdown(f"<style>{css_content}</style>", unsafe_allow_html=True)


def copy_button(text: str, key: str = "") -> str:
    """生成「复制到剪贴板」HTML 按钮。

    点击时通过 JavaScript ``navigator.clipboard.writeText`` 将内容复制到剪贴板。
    返回 HTML 字符串，需在 ``st.markdown(..., unsafe_allow_html=True)`` 中使用。

    Args:
        text: 要复制的内容（会先 HTML 转义）。
        key: 唯一标识，避免同一页面多个按钮冲突。

    Returns:
        可渲染的 HTML 按钮。
    """
    escaped = (
        text.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "&#10;")
        .replace("\r", "")
    )
    # 使用 data-* 属性和全局监听器避免内联 onclick 冲突
    btn_id = f"copy-btn-{key}" if key else f"copy-btn-{hash(text) % 0xFFFFFFFF}"
    return (
        f'<button class="copy-btn" data-copy="{escaped}" id="{btn_id}" '
        f'title="复制到剪贴板" '
        f'style="background:none;border:1px solid #e0e0e0;border-radius:4px;'
        f'cursor:pointer;font-size:0.75rem;padding:2px 8px;color:#666;">'
        f"📋 复制</button>"
    )


def _inject_copy_script() -> None:
    """注入全局剪贴板监听器（只注入一次）。"""
    if "_copy_script_injected" in st.session_state:
        return
    st.session_state["_copy_script_injected"] = True
    st.markdown(
        """
        <script>
        document.addEventListener('click', function(e) {
            const btn = e.target.closest('[data-copy]');
            if (!btn) return;
            const text = btn.getAttribute('data-copy');
            navigator.clipboard.writeText(text).then(() => {
                const orig = btn.textContent;
                btn.textContent = '✅ 已复制';
                setTimeout(() => { btn.textContent = orig; }, 1500);
            }).catch(() => {
                btn.textContent = '❌ 失败';
            });
        });
        </script>
        """,
        unsafe_allow_html=True,
    )


def render_message_actions(content: str, msg_index: int) -> None:
    """渲染消息操作栏（复制 + 重新生成等）。

    放在 AI 消息底部，初始透明，hover 后显现。

    Args:
        content: 消息正文（用于复制）。
        msg_index: 消息在列表中的索引（用于 key 去重）。
    """
    _inject_copy_script()
    html_parts = [
        '<div class="message-actions">',
        copy_button(content, key=f"msg-{msg_index}"),
        "</div>",
    ]
    st.markdown("".join(html_parts), unsafe_allow_html=True)


def typing_indicator() -> str:
    """返回打字动画 HTML。

    用法::
        st.markdown(typing_indicator(), unsafe_allow_html=True)
    """
    return (
        '<div class="typing-indicator" aria-label="AI 正在思考" role="status">'
        '<span class="dot"></span>'
        '<span class="dot"></span>'
        '<span class="dot"></span>'
        "&nbsp;思考中..."
        "</div>"
    )
