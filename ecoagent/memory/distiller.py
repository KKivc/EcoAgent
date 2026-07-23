"""会话蒸馏管道 — LLM 提取对话知识并写入 ChromaDB。

用法::

    distiller = SessionDistiller(
        llm_client=llm_client,
        chroma_collection=chroma_collection,
    )
    chunk_ids = await distiller.distill_one_turn(
        thread_id="t1",
        user_msg="我喜欢华为手机",
        assistant_msg="华为手机很不错",
        turn=1,
    )
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any
from uuid import uuid4

from ecoagent.infra.llm import LLMClient, Message

logger = logging.getLogger(__name__)

# LLM 提取提示词 — 要求返回结构化 JSON
DISTILL_PROMPT = """你是一个对话知识提取器。从以下对话中提取：
- facts: 事实性信息列表（用户陈述的客观事实）
- preferences: 用户偏好列表（用户的喜好/倾向）
- summary: 一句话对话摘要
- questions: 用户提出的问题列表

只返回 JSON，格式为：
{"facts": ["..."], "preferences": ["..."], "summary": "...", "questions": ["..."]}
没有提取到时返回空数组或空字符串。"""


class SessionDistiller:
    """对话蒸馏器 — 将对话原文转化为结构化记忆并写入 L3 存储。

    Args:
        llm_client: LLM 客户端，用于提取对话知识。
        chroma_collection: ChromaDB Collection，用于存储向量化记忆。
        session_factory: 可选的 SQLAlchemy session factory（预留，暂未使用）。
    """

    def __init__(
        self,
        llm_client: LLMClient | Any,
        chroma_collection: Any,
        session_factory: Any = None,
    ) -> None:
        self._llm = llm_client
        self._collection = chroma_collection
        self._session_factory = session_factory

    async def distill_one_turn(
        self,
        thread_id: str,
        user_msg: str,
        assistant_msg: str,
        turn: int = 0,
        source_msg_ids: tuple[str, str] | None = None,
    ) -> list[str]:
        """对单轮对话执行轻量蒸馏。

        流程:
            1. 调用 LLM 提取事实/偏好/摘要/问题
            2. 每条提取结果写入 ChromaDB
            3. 返回写入的 chunk_id 列表

        Args:
            thread_id: 会话 ID。
            user_msg: 用户消息内容。
            assistant_msg: 助手回复内容。
            turn: 轮次序号（用于 metadata）。
            source_msg_ids: (user_msg_id, assistant_msg_id) 可选，用于原文回跳。

        Returns:
            写入 ChromaDB 的 chunk_id 列表。提取失败或无效时返回空列表。
        """
        try:
            # Step 1: LLM 提取
            conversation = f"用户: {user_msg}\n助手: {assistant_msg}"
            response = await self._llm.chat(
                messages=[
                    Message(role="system", content=DISTILL_PROMPT),
                    Message(role="user", content=conversation),
                ],
                temperature=0.3,
                max_tokens=1024,
            )
            if not response.content:
                logger.warning("Distiller: LLM returned empty content for thread %s", thread_id)
                return []

            parsed = json.loads(response.content)
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            logger.warning("Distiller: failed to parse LLM response for thread %s: %s", thread_id, e)
            return []
        except Exception as e:
            logger.warning("Distiller: LLM call failed for thread %s: %s", thread_id, e)
            return []

        # Step 2: 解析并写入 ChromaDB
        try:
            chunk_ids = []
            documents = []
            metadatas_list = []
            ids = []

            for fact_type in ("facts", "preferences", "questions"):
                items = parsed.get(fact_type, [])
                for item in items:
                    if not item or not item.strip():
                        continue
                    doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                    type_label = fact_type.rstrip("es")  # facts→fact, preferences→preference
                    if type_label == "preferenc":
                        type_label = "preference"
                    if type_label == "question":
                        type_label = "question"
                    documents.append(item)
                    metadatas_list.append({
                        "type": type_label,
                        "source_msg_id": (source_msg_ids or ("", ""))[0],
                        "thread_id": thread_id,
                        "turn": turn,
                        "timestamp": time.time(),
                    })
                    ids.append(doc_id)
                    chunk_ids.append(doc_id)

            # summary 单独处理（单条文本而非列表）
            summary = parsed.get("summary", "")
            if summary and summary.strip():
                doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                documents.append(summary)
                metadatas_list.append({
                    "type": "summary",
                    "source_msg_id": (source_msg_ids or ("", ""))[0],
                    "thread_id": thread_id,
                    "turn": turn,
                    "timestamp": time.time(),
                })
                ids.append(doc_id)
                chunk_ids.append(doc_id)

            if not documents:
                return []

            self._collection.add(
                documents=documents,
                ids=ids,
                metadatas=metadatas_list,
            )

            return chunk_ids

        except Exception as e:
            logger.warning("Distiller: ChromaDB write failed for thread %s: %s", thread_id, e)
            return []

    async def distill_session(
        self,
        thread_id: str,
        messages: list[dict[str, Any]],
    ) -> int:
        """批量蒸馏整个会话。

        将消息列表按 (user, assistant) 配对，每对调用一次 ``distill_one_turn``。

        Args:
            thread_id: 会话 ID。
            messages: 消息列表，每项含 ``role`` 和 ``content`` 字段。
                      ``[{"role": "user", "content": "你好"}, {"role": "assistant", "content": "回复"}]``

        Returns:
            写入的总 chunk 数。
        """
        if not messages:
            return 0

        # 配对：user → assistant，跳过孤立的 user 消息
        total_chunks = 0
        for i in range(0, len(messages) - 1, 2):
            user_msg = messages[i]
            asst_msg = messages[i + 1]
            if user_msg.get("role") != "user" or asst_msg.get("role") != "assistant":
                continue

            turn = (i // 2) + 1
            source_ids = (
                user_msg.get("msg_id", ""),
                asst_msg.get("msg_id", ""),
            )
            chunk_ids = await self.distill_one_turn(
                thread_id=thread_id,
                user_msg=user_msg.get("content", ""),
                assistant_msg=asst_msg.get("content", ""),
                turn=turn,
                source_msg_ids=source_ids,
            )
            total_chunks += len(chunk_ids)

        return total_chunks
