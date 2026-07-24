"""Tests — BM25Index (SQLite FTS5 倒排索引)。

测试策略：使用临时文件数据库，每个测试独立路径。
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio


@pytest_asyncio.fixture
async def bm25(tmp_path):
    """创建 BM25Index 实例，测试结束后清理。"""
    from ecoagent.memory.bm25_index import BM25Index

    db_path = os.path.join(tmp_path, "test_bm25.db")
    index = BM25Index(db_path=db_path)
    yield index
    await index.close()


class TestBM25Index:
    """BM25Index — SQLite FTS5 增删查。"""

    @pytest.mark.asyncio
    async def test_add_and_search(self, bm25):
        """添加文档后可以搜索到。"""
        docs = [
            {
                "doc_id": "1",
                "content": "华为手机 mate60 评测",
                "source_msg_id": "mid_1",
                "thread_id": "t1",
                "type": "fact",
                "timestamp": "2025-01-01",
            },
            {
                "doc_id": "2",
                "content": "苹果 iPhone15 价格",
                "source_msg_id": "mid_2",
                "thread_id": "t1",
                "type": "preference",
                "timestamp": "2025-01-02",
            },
        ]
        await bm25.add_documents(docs)

        results = await bm25.search("华为", top_k=5)
        assert len(results) >= 1
        assert results[0]["doc_id"] == "1"
        assert "华为" in results[0]["content"]

    @pytest.mark.asyncio
    async def test_search_empty(self, bm25):
        """空库搜索返回空列表。"""
        results = await bm25.search("任何内容", top_k=5)
        assert results == []

    @pytest.mark.asyncio
    async def test_search_top_k(self, bm25):
        """top_k 参数限制返回结果数。"""
        docs = [
            {
                "doc_id": str(i),
                "content": f"测试文档 {i}",
                "source_msg_id": f"mid_{i}",
                "thread_id": "t1",
                "type": "fact",
                "timestamp": "2025-01-01",
            }
            for i in range(10)
        ]
        await bm25.add_documents(docs)

        results = await bm25.search("测试", top_k=3)
        assert len(results) <= 3

    @pytest.mark.asyncio
    async def test_search_result_fields(self, bm25):
        """搜索结果包含所有必要字段。"""
        docs = [
            {
                "doc_id": "f1",
                "content": "用户喜欢红色手机",
                "source_msg_id": "msg_abc",
                "thread_id": "t1",
                "type": "preference",
                "timestamp": "2025-02-01",
            },
        ]
        await bm25.add_documents(docs)

        results = await bm25.search("红色", top_k=5)
        assert len(results) == 1
        r = results[0]
        assert r["doc_id"] == "f1"
        assert r["content"] == "用户喜欢红色手机"
        assert r["source_msg_id"] == "msg_abc"
        assert r["thread_id"] == "t1"
        assert r["type"] == "preference"
        assert r["timestamp"] == "2025-02-01"
        # BM25 score 字段存在（float）
        assert isinstance(r.get("score"), float)

    @pytest.mark.asyncio
    async def test_multiple_adds_accumulate(self, bm25):
        """多次 add_documents 追加而非覆盖。"""
        await bm25.add_documents(
            [
                {
                    "doc_id": "a",
                    "content": "第一条",
                    "source_msg_id": "m1",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "1",
                },
            ]
        )
        await bm25.add_documents(
            [
                {
                    "doc_id": "b",
                    "content": "第二条",
                    "source_msg_id": "m2",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "2",
                },
            ]
        )

        results = await bm25.search("第", top_k=5)
        assert len(results) == 2

    @pytest.mark.asyncio
    async def test_search_query_empty_returns_empty(self, bm25):
        """空查询字符串返回空列表。"""
        await bm25.add_documents(
            [
                {
                    "doc_id": "x",
                    "content": "测试内容",
                    "source_msg_id": "m1",
                    "thread_id": "t1",
                    "type": "fact",
                    "timestamp": "1",
                },
            ]
        )
        results = await bm25.search("", top_k=5)
        assert results == []

    @pytest.mark.asyncio
    async def test_chinese_tokenization(self, bm25):
        """中文字符可被索引和检索（FTS5 unicode61 以单个字符为 token）。"""
        docs = [
            {
                "doc_id": "zh1",
                "content": "华为手机很好用",
                "source_msg_id": "m1",
                "thread_id": "t1",
                "type": "fact",
                "timestamp": "1",
            },
            {
                "doc_id": "zh2",
                "content": "苹果手机也不错",
                "source_msg_id": "m2",
                "thread_id": "t2",
                "type": "preference",
                "timestamp": "2",
            },
        ]
        await bm25.add_documents(docs)

        # 单字符匹配
        results = await bm25.search("华", top_k=5)
        assert len(results) >= 1
        assert any("华为" in r["content"] for r in results)

    @pytest.mark.asyncio
    async def test_close_idempotent(self, bm25):
        """close() 可多次调用不报错。"""
        await bm25.close()
        await bm25.close()


# 需要 pytest-asyncio fixture 支持
pytest_plugins = ("pytest_asyncio",)
