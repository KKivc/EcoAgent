"""Tests — SessionDistiller（LLM 提取 + ChromaDB 入库）。

测试策略：mock LLM + EphemeralClient ChromaDB，不依赖外部服务。
覆盖：正常提取、异常恢复、类型容错、confidence_score metadata。
"""

from __future__ import annotations

import hashlib

import chromadb
import numpy as np
import pytest
from chromadb import EmbeddingFunction

from ecoagent.infra.llm import LLMResponse


# ── ChromaDB 测试用确定性嵌入函数（同 test_memory.py） ──


class DeterministicEmbedding(EmbeddingFunction):
    """使用文本 hash 作为种子的确定性嵌入函数"""

    def __call__(self, input: chromadb.Documents) -> chromadb.Embeddings:
        result = []
        for text in input:
            h = hashlib.md5(text.encode("utf-8"))
            seed = int(h.hexdigest()[:8], 16)
            rng = np.random.RandomState(seed)
            result.append(rng.rand(384).tolist())
        return result


# ── Mock LLM ─────────────────────────────────────────────


class MockLLMClient:
    """简化 Mock — 只用于 distiller 的 chat 调用。"""

    def __init__(self) -> None:
        self.chat_calls: list[list] = []
        self._responses: list[LLMResponse | None] = []
        self._call_count = 0
        # 默认只返回空结果
        self._responses.append(
            LLMResponse(content='{"facts": [], "preferences": [], "summary": "", "questions": []}')
        )

    def set_response(self, content: str) -> None:
        """将当前响应设为给定内容，并清除后续队列。

        保持向后兼容：将整个响应队列替换成单条。
        """
        self._responses = [LLMResponse(content=content)]
        self._call_count = 0

    def set_response_sequence(self, contents: list[str | None]) -> None:
        """设置响应队列，按调用顺序依次返回。

        None 表示让 chat() 抛出 RuntimeError（模拟 LLM 失败）。
        """
        self._responses = [
            LLMResponse(content=content) if content is not None else None for content in contents
        ]
        self._call_count = 0

    async def chat(self, messages, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_calls.append(messages)
        idx = self._call_count
        self._call_count += 1

        if idx >= len(self._responses):
            raise RuntimeError(f"No more mock responses (call #{idx})")

        response = self._responses[idx]
        if response is None or response.content is None:
            raise RuntimeError("LLM error")
        return response


# ── Fixtures ─────────────────────────────────────────────


@pytest.fixture
def chroma_collection():
    """创建一个临时 ChromaDB 集合。"""
    client = chromadb.EphemeralClient()
    collection = client.create_collection(
        "ecoagent_facts",
        embedding_function=DeterministicEmbedding(),
    )
    yield collection
    client.delete_collection("ecoagent_facts")


@pytest.fixture
def mock_llm():
    return MockLLMClient()


# ═══════════════════════════════════════════════════════════
# SessionDistiller 测试
# ═══════════════════════════════════════════════════════════


class TestDistillOneTurn:
    """SessionDistiller.distill_one_turn"""

    # ── 正常流程 ──

    @pytest.mark.asyncio
    async def test_distill_one_turn_stores_chunks(self, mock_llm, chroma_collection):
        """LLM 返回新格式（FactItem）→ 正确写入 ChromaDB。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "喜欢华为手机", "confidence": 0.9}, {"text": "购买过 mate60", "confidence": 0.85}], '
            '"preferences": [{"text": "偏爱黑色", "confidence": 0.8}], '
            '"summary": "用户讨论手机偏好", '
            '"questions": ["华为 mate70 什么时候出"]}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn(
            thread_id="t_test",
            user_msg="我喜欢华为手机",
            assistant_msg="华为手机很不错",
        )

        # 应写入 5 条（facts 2 + preferences 1 + summary 1 + questions 1）
        assert len(chunk_ids) >= 5
        assert all(isinstance(cid, str) for cid in chunk_ids)

        # 验证 ChromaDB 中确实有数据
        query_result = chroma_collection.query(
            query_texts=["华为"],
            n_results=10,
        )
        docs = query_result.get("documents", [[]])[0]
        assert len(docs) >= 1

        # 验证 metadata 包含必填字段
        metadatas = query_result.get("metadatas", [[]])[0]
        for md in metadatas:
            assert md.get("thread_id") == "t_test"
            assert md.get("type") in ("fact", "preference", "summary", "question")

    @pytest.mark.asyncio
    async def test_distill_one_turn_metadata_confidence(self, mock_llm, chroma_collection):
        """ChromaDB metadata 包含 confidence 字段。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "用户喜欢华为", "confidence": 0.92}], '
            '"preferences": [{"text": "偏好性价比", "confidence": 0.75}], '
            '"summary": "summary", '
            '"questions": ["有什么手机"]}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        await distiller.distill_one_turn("t_conf", "手机", "推荐", turn=1)

        query_result = chroma_collection.query(query_texts=["手机"], n_results=10)
        metadatas = query_result.get("metadatas", [[]])[0]

        # fact 的 confidence 应为 0.92
        fact_md = next(md for md in metadatas if md["type"] == "fact")
        assert fact_md["confidence"] == 0.92

        # preference 的 confidence 应为 0.75
        pref_md = next(md for md in metadatas if md["type"] == "preference")
        assert pref_md["confidence"] == 0.75

        # question 的 confidence 应为 0.7（默认值）
        q_md = next(md for md in metadatas if md["type"] == "question")
        assert q_md["confidence"] == 0.7

        # summary 的 confidence 应为 0.8（默认值）
        s_md = next(md for md in metadatas if md["type"] == "summary")
        assert s_md["confidence"] == 0.8

    @pytest.mark.asyncio
    async def test_distill_one_turn_stores_metadata(self, mock_llm, chroma_collection):
        """ChromaDB metadata 包含 type/source_msg_id/thread_id/turn/timestamp/confidence。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "用户喜欢华为", "confidence": 0.88}], '
            '"preferences": [], "summary": "", "questions": []}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        await distiller.distill_one_turn("t_md", "华为手机", "推荐 mate60", turn=1)

        query_result = chroma_collection.query(query_texts=["华为"], n_results=5)
        metadatas = query_result.get("metadatas", [[]])[0]
        assert len(metadatas) >= 1
        md = metadatas[0]
        assert md["type"] == "fact"
        assert md["thread_id"] == "t_md"
        assert md.get("turn") == 1
        assert "source_msg_id" in md
        assert "timestamp" in md
        assert md.get("confidence") == 0.88

    # ── 空/无效结果 ──

    @pytest.mark.asyncio
    async def test_distill_one_turn_llm_fails_returns_empty(self, mock_llm, chroma_collection):
        """LLM 抛出异常 → distiller 返回空列表，不传播异常。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response_sequence([None])  # 全部失败

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        result = await distiller.distill_one_turn("t1", "你好", "你好！")
        assert result == []

    @pytest.mark.asyncio
    async def test_distill_one_turn_invalid_json_returns_empty(self, mock_llm, chroma_collection):
        """LLM 返回非 JSON 且无代码块 → distiller 返回空列表。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response("不是 JSON 文本")

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        result = await distiller.distill_one_turn("t2", "你好", "回复")
        assert result == []

    @pytest.mark.asyncio
    async def test_distill_one_turn_empty_extraction(self, mock_llm, chroma_collection):
        """LLM 返回全部空列表 → 不应写入 ChromaDB。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response('{"facts": [], "preferences": [], "summary": "", "questions": []}')

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t3", "你好", "回复")
        assert chunk_ids == []  # 没有有效内容时不应提交

        # ChromaDB 应为空
        query_result = chroma_collection.query(query_texts=["你好"], n_results=5)
        docs = query_result.get("documents", [[]])[0]
        assert len(docs) == 0

    # ── 重试机制 ──

    @pytest.mark.asyncio
    async def test_retry_on_json_failure(self, mock_llm, chroma_collection):
        """第一次返回无效 JSON，重试后返回有效 JSON → 写入成功。"""
        from ecoagent.memory.distiller import SessionDistiller

        valid_json = (
            '{"facts": [{"text": "成功", "confidence": 0.9}], '
            '"preferences": [], "summary": "成功", "questions": []}'
        )
        mock_llm.set_response_sequence(["{broken json}", valid_json])

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_retry", "hi", "hello")
        assert len(chunk_ids) >= 2  # fact + summary
        assert len(mock_llm.chat_calls) == 2  # 确认有 2 次调用

    @pytest.mark.asyncio
    async def test_retry_fails_twice_returns_empty(self, mock_llm, chroma_collection):
        """两次都返回无效 JSON → 最终返回空列表。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response_sequence(["{bad json}", "{also bad}"])

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_bad2x", "hi", "hello")
        assert chunk_ids == []
        assert len(mock_llm.chat_calls) == 2

    # ── JSON 代码块 fallback ──

    @pytest.mark.asyncio
    async def test_json_code_block_fallback(self, mock_llm, chroma_collection):
        """LLM 用 ```json 代码块包裹 JSON → 应正常提取。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '这里是一些额外文字\n```json\n{"facts": [{"text": "事实A", "confidence": 0.9}], '
            '"preferences": [], "summary": "摘要", "questions": []}\n```\n末尾文字'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_cb", "hi", "reply")
        assert len(chunk_ids) >= 2

    # ── 旧格式兼容 ──

    @pytest.mark.asyncio
    async def test_legacy_string_format(self, mock_llm, chroma_collection):
        """旧版纯字符串格式（facts: ["str"]）→ 自动兜底为 FactItem(confidence=0.7)。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": ["喜欢华为"], "preferences": ["偏爱黑色"], '
            '"summary": "旧格式兼容", "questions": ["有手机吗"]}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_legacy", "hi", "hi")
        assert len(chunk_ids) >= 4

        # 验证 confidence 默认为 0.7
        query_result = chroma_collection.query(query_texts=["华为"], n_results=10)
        metadatas = query_result.get("metadatas", [[]])[0]
        fact_md = next(md for md in metadatas if md["type"] == "fact")
        assert fact_md["confidence"] == 0.7

    @pytest.mark.asyncio
    async def test_legacy_mixed_format(self, mock_llm, chroma_collection):
        """混合格式（部分FactItem部分字符串）→ 各自正确解析。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "FactItem格式", "confidence": 0.95}, "纯字符串"], '
            '"preferences": [], "summary": "", "questions": []}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_mixed", "hi", "hi")
        assert len(chunk_ids) == 2

        query_result = chroma_collection.query(query_texts=["FactItem"], n_results=10)
        metadatas = query_result.get("metadatas", [[]])[0]
        # confidence 分别为 0.95（FactItem）和 0.7（纯字符串）
        confidences = [md["confidence"] for md in metadatas]
        assert 0.95 in confidences
        assert 0.7 in confidences

    # ── 类型容错 ──

    @pytest.mark.asyncio
    async def test_type_guard_string_instead_of_list(self, mock_llm, chroma_collection):
        """LLM 将 facts 输出为字符串而非列表 → `_coerce_to_list` 转为单元素列表兜底。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": "这是一个事实字符串", "preferences": [], "summary": "", "questions": []}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_guard", "hi", "hi")
        # facts 虽然是字符串，但 _coerce_to_list 会将其转为 `["这是一个事实字符串"]`
        # _coerce_fact_list 会将其产出 1 个 FactItem
        assert len(chunk_ids) == 1

    @pytest.mark.asyncio
    async def test_type_guard_questions_not_list(self, mock_llm, chroma_collection):
        """questions 字段为字符串而非列表 → 降级为空列表。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [], "preferences": [], "summary": "test", "questions": "是一个问题"}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_qguard", "hi", "hi")
        # 应有 1 个 summary，但 questions 为空
        assert len(chunk_ids) == 1

    @pytest.mark.asyncio
    async def test_confidence_defaults(self, mock_llm, chroma_collection):
        """FactItem 无 confidence 字段 → 默认 0.7。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "无confidence字段"}], "preferences": [], '
            '"summary": "", "questions": []}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_defconf", "hi", "hi")
        assert len(chunk_ids) == 1

        query_result = chroma_collection.query(query_texts=["无confidence"], n_results=5)
        metadatas = query_result.get("metadatas", [[]])[0]
        assert metadatas[0]["confidence"] == 0.7

    @pytest.mark.asyncio
    async def test_empty_fact_text_skipped(self, mock_llm, chroma_collection):
        """FactItem 中的空 text → 跳过。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "", "confidence": 0.9}, {"text": "有效事实", "confidence": 0.8}], '
            '"preferences": [], "summary": "", "questions": []}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        chunk_ids = await distiller.distill_one_turn("t_empty", "hi", "hi")
        assert len(chunk_ids) == 1  # 只有有效事实


class TestDistillSession:
    """SessionDistiller.distill_session"""

    @pytest.mark.asyncio
    async def test_distill_session_processes_all_turns(self, mock_llm, chroma_collection):
        """输入多条消息 → 每条调用一次 LLM。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response_sequence(
            [
                '{"facts": [{"text": "事实1", "confidence": 0.9}], "preferences": [], "summary": "轮次1", "questions": []}',
                '{"facts": [{"text": "事实2", "confidence": 0.9}], "preferences": [], "summary": "轮次2", "questions": []}',
            ]
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        messages = [
            {"role": "user", "content": "你好"},
            {"role": "assistant", "content": "你好！"},
            {"role": "user", "content": "有手机吗"},
            {"role": "assistant", "content": "有，很多款"},
        ]

        total = await distiller.distill_session("t_sess", messages)
        # 2 轮对话 × 每次返回 2 条（fact + summary）= at least 2
        assert total >= 2

    @pytest.mark.asyncio
    async def test_distill_session_empty_messages(self, mock_llm, chroma_collection):
        """空消息列表 → 返回 0。"""
        from ecoagent.memory.distiller import SessionDistiller

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        total = await distiller.distill_session("t_empty", [])
        assert total == 0

    @pytest.mark.asyncio
    async def test_distill_session_odd_messages(self, mock_llm, chroma_collection):
        """奇数条消息（最后一条 user 无回复）→ 只处理偶数对。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": [{"text": "fact", "confidence": 0.9}], "preferences": [], "summary": "", "questions": []}'
        )

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        messages = [
            {"role": "user", "content": "第一条"},
            {"role": "assistant", "content": "回复一"},
            {"role": "user", "content": "第二条无回复"},
        ]

        total = await distiller.distill_session("t_odd", messages)
        assert total >= 1  # 只有第一对处理了
