"""Tests — SessionDistiller（LLM 提取 + ChromaDB 入库）。

测试策略：mock LLM + EphemeralClient ChromaDB，不依赖外部服务。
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
        self._response = LLMResponse(content='{"facts": [], "preferences": [], "summary": "", "questions": []}')

    def set_response(self, content: str) -> None:
        self._response = LLMResponse(content=content)

    async def chat(self, messages, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_calls.append(messages)
        if self._response.content is None:
            raise RuntimeError("LLM error")
        return self._response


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

    @pytest.mark.asyncio
    async def test_distill_one_turn_stores_chunks(self, mock_llm, chroma_collection):
        """LLM 返回结构化数据后被写入 ChromaDB。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": ["喜欢华为手机", "购买过 mate60"], '
            '"preferences": ["偏爱黑色"], '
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

        # 应写入 4 条（facts 2 + preferences 1 + summary 1 + questions 1）
        assert len(chunk_ids) >= 4
        assert all(isinstance(cid, str) for cid in chunk_ids)

        # 验证 ChromaDB 中确实有数据
        query_result = chroma_collection.query(
            query_texts=["华为"],
            n_results=10,
        )
        docs = query_result.get("documents", [[]])[0]
        assert len(docs) >= 1

        # 验证 metadata 包含 type / source_msg_id / thread_id
        metadatas = query_result.get("metadatas", [[]])[0]
        for md in metadatas:
            assert md.get("thread_id") == "t_test"
            assert md.get("type") in ("fact", "preference", "summary", "question")

    @pytest.mark.asyncio
    async def test_distill_one_turn_llm_fails_returns_empty(self, mock_llm, chroma_collection):
        """LLM 抛出异常 → distiller 返回空列表，不传播异常。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm._response = LLMResponse(content=None)  # 会触发 RuntimeError

        distiller = SessionDistiller(
            llm_client=mock_llm,
            chroma_collection=chroma_collection,
            session_factory=None,
        )

        result = await distiller.distill_one_turn("t1", "你好", "你好！")
        assert result == []

    @pytest.mark.asyncio
    async def test_distill_one_turn_invalid_json_returns_empty(self, mock_llm, chroma_collection):
        """LLM 返回非 JSON → distiller 返回空列表。"""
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

        mock_llm.set_response(
            '{"facts": [], "preferences": [], "summary": "", "questions": []}'
        )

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

    @pytest.mark.asyncio
    async def test_distill_one_turn_stores_metadata(self, mock_llm, chroma_collection):
        """ChromaDB metadata 包含 type/source_msg_id/thread_id/turn/timestamp。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": ["用户喜欢华为"], "preferences": [], "summary": "", "questions": []}'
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


class TestDistillSession:
    """SessionDistiller.distill_session"""

    @pytest.mark.asyncio
    async def test_distill_session_processes_all_turns(self, mock_llm, chroma_collection):
        """输入多条消息 → 每条调用一次 LLM。"""
        from ecoagent.memory.distiller import SessionDistiller

        mock_llm.set_response(
            '{"facts": ["测试事实"], "preferences": [], "summary": "轮次摘要", "questions": []}'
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
        # 2 轮对话 × 每次返回 2 条事实+摘要 = at least 2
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
            '{"facts": ["fact"], "preferences": [], "summary": "", "questions": []}'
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
