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
from ecoagent.infra.prompts import DISTILL_PROMPT

logger = logging.getLogger(__name__)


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
        bm25_index: Any = None,
    ) -> None:
        """初始化会话蒸馏器。

        Args:
            llm_client: LLM 客户端，用于提取对话知识。
            chroma_collection: ChromaDB Collection，用于存储向量化记忆。
            session_factory: 可选的 SQLAlchemy session factory。
            bm25_index: 可选的 BM25Index 实例。传入后蒸馏结果同时写入 BM25 FTS 索引。
        """
        self._llm = llm_client
        self._collection = chroma_collection
        self._session_factory = session_factory
        self._bm25_index = bm25_index

    async def distill_one_turn(
        self,
        thread_id: str,
        user_msg: str,
        assistant_msg: str,
        user_id: int = 0,
        turn: int = 0,
        source_msg_ids: tuple[str, str] | None = None,
    ) -> list[str]:
        """对单轮对话执行轻量蒸馏。

        流程:
            1. 调用 LLM 提取事实/偏好/摘要/问题/画像
            2. 每条提取结果写入 ChromaDB
            3. 画像合并写入 SQLite User 表
            4. 返回写入的 chunk_id 列表

        Args:
            thread_id: 会话 ID。
            user_msg: 用户消息内容。
            assistant_msg: 助手回复内容。
            user_id: 用户 ID（用于画像写入 User 表）。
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
            logger.warning(
                "Distiller: failed to parse LLM response for thread %s: %s", thread_id, e
            )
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

            # 显式映射表，避免 rstrip 字符集语义陷阱
            TYPE_LABEL_MAP = {"facts": "fact", "preferences": "preference", "questions": "question"}
            for fact_type in ("facts", "preferences", "questions"):
                items = parsed.get(fact_type, [])
                for item in items:
                    if not item or not item.strip():
                        continue
                    doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                    type_label = TYPE_LABEL_MAP.get(fact_type, "fact")
                    documents.append(item)
                    metadatas_list.append(
                        {
                            "type": type_label,
                            "source_msg_id": (source_msg_ids or ("", ""))[0],
                            "thread_id": thread_id,
                            "turn": turn,
                            "timestamp": time.time(),
                            "user_id": user_id,
                        }
                    )
                    ids.append(doc_id)
                    chunk_ids.append(doc_id)

            # summary 单独处理（单条文本而非列表）
            summary = parsed.get("summary", "")
            if summary and summary.strip():
                doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                documents.append(summary)
                metadatas_list.append(
                    {
                        "type": "summary",
                        "source_msg_id": (source_msg_ids or ("", ""))[0],
                        "thread_id": thread_id,
                        "turn": turn,
                        "timestamp": time.time(),
                        "user_id": user_id,
                    }
                )
                ids.append(doc_id)
                chunk_ids.append(doc_id)

            if not documents:
                return []

            self._collection.add(
                documents=documents,
                ids=ids,
                metadatas=metadatas_list,
            )

            # Step 2b: 同步写入 BM25 全文索引（如果配置了 bm25_index）
            if self._bm25_index is not None:
                try:
                    bm25_docs = []
                    for i, doc_id in enumerate(ids):
                        bm25_docs.append(
                            {
                                "doc_id": doc_id,
                                "content": documents[i],
                                "source_msg_id": metadatas_list[i].get("source_msg_id", ""),
                                "thread_id": metadatas_list[i].get("thread_id", ""),
                                "type": metadatas_list[i].get("type", "fact"),
                                "timestamp": str(metadatas_list[i].get("timestamp", time.time())),
                                "user_id": str(metadatas_list[i].get("user_id", 0)),
                            }
                        )
                    # BM25 docs 中包含 user_id（虽然 FTS 不索引，但后续可扩展）
                    await self._bm25_index.add_documents(bm25_docs)
                except Exception:
                    logger.warning(
                        "Distiller: BM25 write failed for thread %s", thread_id, exc_info=True
                    )

            # Step 3: 画像写入/合并到 SQLite User 表
            profile = parsed.get("profile")
            if profile and self._session_factory and user_id:
                try:
                    from ecoagent.data.models import User

                    async with self._session_factory() as session:
                        user = await session.get(User, user_id)
                        if user is None:
                            user = User(
                                id=user_id,
                                name=profile.get("name", f"用户{user_id}"),
                            )
                            session.add(user)

                        if profile.get("name"):
                            user.name = profile["name"]
                        if profile.get("level"):
                            user.level = profile["level"]

                        existing = {}
                        if user.preferences:
                            try:
                                existing = json.loads(user.preferences)
                            except (json.JSONDecodeError, TypeError):
                                existing = {}

                        if profile.get("tags"):
                            existing_tags = set(existing.get("tags", []))
                            existing["tags"] = list(existing_tags | set(profile["tags"]))

                        if profile.get("description"):
                            existing["description"] = profile["description"]

                        user.preferences = json.dumps(existing, ensure_ascii=False)
                        await session.commit()
                except Exception as e:
                    logger.warning("Distiller: failed to save profile for user %s: %s", user_id, e)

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
