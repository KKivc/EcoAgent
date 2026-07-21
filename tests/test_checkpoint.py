"""测试 — Checkpoint 模块与 Agent 集成"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ecoagent.agent import CustomerServiceAgent
from ecoagent.agent.checkpoint import create_checkpointer
from ecoagent.config import Config
from ecoagent.data.models import Base, Product
from ecoagent.infra.llm import LLMClient, LLMResponse, Message

TEST_DB_URL = "sqlite+aiosqlite://"


def _seed_products(session: AsyncSession):
    """插入测试商品数据"""
    session.add_all(
        [
            Product(
                id=1,
                name="华为Mate50手机",
                description="高端旗舰手机",
                price=6999.0,
                original_price=7999.0,
                category="手机",
                brand="华为",
                stock=10,
                rating=4.8,
            ),
        ]
    )


@pytest_asyncio.fixture
async def seeded_session():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        _seed_products(s)
        await s.flush()
        yield s
    await engine.dispose()


# ── Mock LLM Client ──────────────────────────────────


class MockLLMClient(LLMClient):
    """可控的 Mock LLM Client，记录调用次数。"""

    def __init__(self):
        self.chat_calls: list[list[Message]] = []
        self.chat_with_tools_calls: list[tuple[list[Message], list[dict]]] = []
        self._chat_response = LLMResponse(content="")
        self._chat_with_tools_response = LLMResponse(content="")

    def set_chat_response(self, response: LLMResponse):
        self._chat_response = response

    async def chat(self, messages, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_calls.append(messages)
        return self._chat_response

    async def chat_stream(self, messages, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_calls.append(messages)
        yield self._chat_response.content

    async def chat_with_tools(self, messages, tools, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_with_tools_calls.append((messages, tools))
        return self._chat_with_tools_response


@pytest.fixture
def mock_llm():
    return MockLLMClient()


@pytest.fixture
def config():
    return Config(
        llm_api_key="sk-test",
        llm_base_url="https://api.example.com/v1",
        llm_model="gpt-4o-mini",
    )


# ── create_checkpointer ──────────────────────────────


class TestCreateCheckpointer:
    """create_checkpointer 单元测试"""

    def test_creates_memory_saver(self):
        """返回有效的 MemorySaver 实例"""
        cp = create_checkpointer()
        assert cp is not None


# ── Agent Checkpoint 集成 ────────────────────────────


class TestCheckpointIntegration:
    """CustomerServiceAgent 与 Checkpoint 集成"""

    @pytest.mark.asyncio
    async def test_agent_has_checkpointer(self, config, seeded_session, mock_llm):
        """Agent 初始化后 _checkpointer 存在"""
        agent = CustomerServiceAgent(
            config=config,
            session=seeded_session,
            llm_client=mock_llm,
            thread_id="test-thread-1",
        )
        assert agent._checkpointer is not None

    @pytest.mark.asyncio
    async def test_chat_with_thread_id(self, config, seeded_session, mock_llm):
        """指定 thread_id 后 chat() 正常工作"""
        agent = CustomerServiceAgent(
            config=config,
            session=seeded_session,
            llm_client=mock_llm,
            thread_id="test-thread-2",
        )
        mock_llm.set_chat_response(LLMResponse(content="您好！"))
        response = await agent.chat("你好")
        assert isinstance(response, str)
        assert len(response) > 0

    @pytest.mark.asyncio
    async def test_reset_conversation_clears_state(self, config, seeded_session, mock_llm):
        """reset_conversation() 清空消息并更新 thread_id"""
        agent = CustomerServiceAgent(
            config=config,
            session=seeded_session,
            llm_client=mock_llm,
            thread_id="test-thread-3",
        )
        old_thread_id = agent.thread_id

        mock_llm.set_chat_response(LLMResponse(content="回复"))
        await agent.chat("消息")

        assert len(agent.get_conversation_history()) == 2

        agent.reset_conversation()
        assert len(agent.get_conversation_history()) == 0
        assert agent.thread_id != old_thread_id
