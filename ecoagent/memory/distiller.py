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
import re
import time
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from ecoagent.infra.llm import LLMClient, Message
from ecoagent.infra.prompts import DISTILL_PROMPT

logger = logging.getLogger(__name__)

# ── Pydantic schema ────────────────────────────────────


class FactItem(BaseModel):
    """单条事实 / 偏好，带置信度评分。"""

    text: str = Field(..., min_length=1, description="原子信息文本")
    confidence: float = Field(
        ..., ge=0.5, le=1.0, description="LLM 置信度评分：0.5 模糊，0.7 倾向，0.9 明确"
    )


class ProfileInfo(BaseModel):
    """用户画像（本轮新增信息，不累积不合并）。"""

    name: str = Field(default="", description="用户姓名")
    level: str = Field(default="", description="会员等级")
    tags: list[str] = Field(default_factory=list, description="用户标签")
    description: str = Field(default="", description="一句话特征描述")


class DistillOutput(BaseModel):
    """LLM 蒸馏输出的完整结构化 schema。

    所有字段均提供合理的空值默认，LLM 可省略无数据字段。
    """

    facts: list[FactItem] = Field(default_factory=list)
    preferences: list[FactItem] = Field(default_factory=list)
    summary: str = Field(default="")
    questions: list[str] = Field(default_factory=list)
    profile: ProfileInfo = Field(default_factory=ProfileInfo)


# ── Regex fallback ─────────────────────────────────────

_RE_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def _try_extract_json(text: str) -> str | None:
    """从 LLM 输出的文本中提取 JSON 对象字符串。

    尝试顺序：
    1. 直接解析（完整返回已经是 JSON）
    2. 提取 ```json ... ``` 代码块
    3. 正则提取第一个 { ... } 对象
    """
    text = text.strip()
    if not text:
        return None

    # 尝试 1：直接解析
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    # 尝试 2：提取 ```json ... ``` 代码块
    code_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if code_match:
        candidate = code_match.group(1).strip()
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

    # 尝试 3：正则提取第一个完整 JSON 对象
    obj_match = _RE_JSON_OBJECT.search(text)
    if obj_match:
        candidate = obj_match.group(0)
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

    return None


# ── Validation helpers ─────────────────────────────────


def _coerce_to_list(value: Any) -> list:
    """类型守卫：确保值是 list。

    处理 LLM 输出中 facts/preferences 误输出为字符串的情况。
    """
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        # 字符串 → 尝试按换行/逗号拆分兜底
        return [item.strip() for item in re.split(r"[,;\n]+", value) if item.strip()]
    return []


def _is_string_list(value: Any) -> bool:
    """检查 value 是否为字符串列表（用于 questions 字段校验）。"""
    return isinstance(value, list) and all(isinstance(i, str) for i in value)


def _is_fact_item_list(value: Any) -> bool:
    """检查 value 是否为 FactItem 兼容的字典列表。"""
    if not isinstance(value, list):
        return False
    for item in value:
        if isinstance(item, dict) and "text" in item:
            continue
        return False
    return True


# ── Distiller ──────────────────────────────────────────


class SessionDistiller:
    """对话蒸馏器 — 将对话原文转化为结构化记忆并写入 L3 存储。

    Args:
        llm_client: LLM 客户端，用于提取对话知识。
        chroma_collection: ChromaDB Collection，用于存储向量化记忆。
        session_factory: 可选的 SQLAlchemy session factory（预留，暂未使用）。
    """

    _MAX_RETRIES = 1
    """JSON 解析失败时的 LLM 重试次数。"""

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
            1. 调用 LLM 提取事实/偏好/摘要/问题/画像（失败时自动重试一次）
            2. 使用 Pydantic schema 校验类型，自动修正常见格式偏差
            3. 每条提取结果写入 ChromaDB（含 confidence_score metadata）
            4. 画像合并写入 SQLite User 表
            5. 返回写入的 chunk_id 列表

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
        parsed = await self._call_llm_with_retry(thread_id, user_msg, assistant_msg)
        if parsed is None:
            return []

        return await self._write_to_stores(
            thread_id=thread_id,
            parsed=parsed,
            user_id=user_id,
            turn=turn,
            source_msg_ids=source_msg_ids,
        )

    # ── LLM 调用（含重试） ─────────────────────────────

    async def _call_llm_with_retry(
        self,
        thread_id: str,
        user_msg: str,
        assistant_msg: str,
    ) -> DistillOutput | None:
        """调用 LLM 进行蒸馏提取，失败时自动重试一次。

        Args:
            thread_id: 会话 ID（仅用于日志）。
            user_msg: 用户消息。
            assistant_msg: 助手回复。

        Returns:
            DistillOutput 或 None（所有尝试均失败时）。
        """
        conversation = f"用户: {user_msg}\n助手: {assistant_msg}"

        for attempt in range(self._MAX_RETRIES + 1):
            try:
                response = await self._llm.chat(
                    messages=[
                        Message(role="system", content=DISTILL_PROMPT),
                        Message(role="user", content=conversation),
                    ],
                    temperature=0.3 if attempt == 0 else 0.0,
                    max_tokens=1024,
                )
                if not response.content:
                    logger.warning(
                        "Distiller: LLM returned empty content for thread %s (attempt %d)",
                        thread_id,
                        attempt,
                    )
                    continue

                # 正则 fallback 提取 JSON
                json_str = _try_extract_json(response.content)
                if json_str is None:
                    logger.warning(
                        "Distiller: no valid JSON found in response for thread %s (attempt %d)",
                        thread_id,
                        attempt,
                    )
                    continue

                raw = json.loads(json_str)
                # Pydantic schema 校验 + 类型修正
                return self._validate_and_coerce(raw)

            except (json.JSONDecodeError, TypeError, ValueError) as e:
                logger.warning(
                    "Distiller: failed to parse LLM response for thread %s (attempt %d): %s",
                    thread_id,
                    attempt,
                    e,
                )
                continue
            except Exception as e:
                logger.warning(
                    "Distiller: LLM call failed for thread %s (attempt %d): %s",
                    thread_id,
                    attempt,
                    e,
                )
                continue

        logger.error(
            "Distiller: all %d attempts failed for thread %s", self._MAX_RETRIES + 1, thread_id
        )
        return None

    # ── 校验 + 修正 ────────────────────────────────────

    @staticmethod
    def _validate_and_coerce(raw: dict) -> DistillOutput:
        """校验并修正 LLM 输出。

        Pydantic 负责任的校验：
        - facts/preferences 必须是 `[{"text": str, "confidence": float}]` 格式
        - questions 必须是字符串列表
        - summary 必须是字符串
        - 类型不匹配时静默丢弃该字段（不崩溃）

        同时兼容旧版纯字符串格式（"facts": ["str"]）的降级处理。
        """
        # facts: 尝试解析为 FactItem 列表
        facts_raw = _coerce_to_list(raw.get("facts", []))
        facts = SessionDistiller._coerce_fact_list(facts_raw)

        preferences_raw = _coerce_to_list(raw.get("preferences", []))
        preferences = SessionDistiller._coerce_fact_list(preferences_raw)

        # questions: 必须是字符串列表
        questions = raw.get("questions", [])
        if not _is_string_list(questions):
            questions = []

        # summary: 必须是字符串
        summary = raw.get("summary", "")
        if not isinstance(summary, str):
            summary = str(summary) if summary else ""

        # profile: 尝试为 ProfileInfo
        profile_raw = raw.get("profile", {})
        if isinstance(profile_raw, dict):
            try:
                profile = ProfileInfo(**profile_raw)
            except (TypeError, ValueError):
                profile = ProfileInfo()
        else:
            profile = ProfileInfo()

        return DistillOutput(
            facts=facts,
            preferences=preferences,
            summary=summary,
            questions=questions,
            profile=profile,
        )

    @staticmethod
    def _coerce_fact_list(items: list) -> list[FactItem]:
        """将各种可能的输入格式统一为 FactItem 列表。

        兼容:
        - 新格式: [{"text": "...", "confidence": 0.9}, ...]
        - 旧格式: ["原子事实", ...]  → 自动添加默认 confidence=0.7
        - 混合格式: [{"text": "..."}, "字符串"]  → 各自补齐
        """
        result: list[FactItem] = []
        for item in items:
            if isinstance(item, str) and item.strip():
                # 旧版纯字符串格式 → 默认 confidence 0.7
                result.append(FactItem(text=item.strip(), confidence=0.7))
            elif isinstance(item, dict):
                text = item.get("text", "")
                if not isinstance(text, str) or not text.strip():
                    continue
                confidence = item.get("confidence")
                if confidence is None:
                    # 无 confidence 字段 → 默认 0.7
                    confidence = 0.7
                try:
                    result.append(FactItem(text=text.strip(), confidence=float(confidence)))
                except (TypeError, ValueError):
                    result.append(FactItem(text=text.strip(), confidence=0.7))
        return result

    # ── 写入存储 ──────────────────────────────────────

    async def _write_to_stores(
        self,
        thread_id: str,
        parsed: DistillOutput,
        user_id: int,
        turn: int,
        source_msg_ids: tuple[str, str] | None = None,
    ) -> list[str]:
        """将校验后的蒸馏结果写入 ChromaDB + BM25（可选） + SQLite 画像。

        Returns:
            写入的 chunk_id 列表。
        """
        try:
            chunk_ids = []
            documents = []
            metadatas_list = []
            ids = []

            # facts + preferences 使用带 confidence 的 FactItem
            for fact_type, items in [("fact", parsed.facts), ("preference", parsed.preferences)]:
                for item in items:
                    if not item.text:
                        continue
                    doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                    documents.append(item.text)
                    metadatas_list.append(
                        {
                            "type": fact_type,
                            "confidence": item.confidence,
                            "source_msg_id": (source_msg_ids or ("", ""))[0],
                            "thread_id": thread_id,
                            "turn": turn,
                            "timestamp": time.time(),
                            "user_id": user_id,
                        }
                    )
                    ids.append(doc_id)
                    chunk_ids.append(doc_id)

            # questions（字符串列表，无 confidence）
            for q in parsed.questions:
                if not q or not q.strip():
                    continue
                doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                documents.append(q)
                metadatas_list.append(
                    {
                        "type": "question",
                        "confidence": 0.7,
                        "source_msg_id": (source_msg_ids or ("", ""))[0],
                        "thread_id": thread_id,
                        "turn": turn,
                        "timestamp": time.time(),
                        "user_id": user_id,
                    }
                )
                ids.append(doc_id)
                chunk_ids.append(doc_id)

            # summary（字符串，无 confidence）
            if parsed.summary and parsed.summary.strip():
                doc_id = f"chunk_{thread_id}_{uuid4().hex[:8]}"
                documents.append(parsed.summary)
                metadatas_list.append(
                    {
                        "type": "summary",
                        "confidence": 0.8,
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

            # Step 2b: 同步写入 BM25 全文索引
            if self._bm25_index is not None:
                await self._write_bm25(ids, documents, metadatas_list)

            # Step 3: 画像写入/合并到 SQLite User 表
            if parsed.profile and self._session_factory and user_id:
                await self._write_profile(parsed.profile, user_id)

            return chunk_ids

        except Exception as e:
            logger.warning("Distiller: ChromaDB write failed for thread %s: %s", thread_id, e)
            return []

    async def _write_bm25(
        self,
        ids: list[str],
        documents: list[str],
        metadatas_list: list[dict],
    ) -> None:
        """同步写入 BM25 全文索引。

        失败时只记录警告，不影响主流程。
        """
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
            await self._bm25_index.add_documents(bm25_docs)
        except Exception:
            logger.warning("Distiller: BM25 write failed", exc_info=True)

    async def _write_profile(self, profile: ProfileInfo, user_id: int) -> None:
        """将 profile 合并写入 SQLite User 表。

        Args:
            profile: 校验后的画像信息。
            user_id: 用户 ID。
        """
        try:
            from ecoagent.data.models import User

            async with self._session_factory() as session:
                user = await session.get(User, user_id)
                if user is None:
                    user = User(
                        id=user_id,
                        name=profile.name or f"用户{user_id}",
                    )
                    session.add(user)

                if profile.name:
                    user.name = profile.name
                if profile.level:
                    user.level = profile.level

                existing = {}
                if user.preferences:
                    try:
                        existing = json.loads(user.preferences)
                    except (json.JSONDecodeError, TypeError):
                        existing = {}

                if profile.tags:
                    existing_tags = set(existing.get("tags", []))
                    existing["tags"] = list(existing_tags | set(profile.tags))

                if profile.description:
                    existing["description"] = profile.description

                user.preferences = json.dumps(existing, ensure_ascii=False)
                await session.commit()
        except Exception as e:
            logger.warning("Distiller: failed to save profile for user %s: %s", user_id, e)

    # ── 批量蒸馏 ──────────────────────────────────────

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
