"""测试 — Agent 层（CustomerServiceAgent + LangGraph 图）"""

from __future__ import annotations

import pytest
import pytest_asyncio
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ecoagent.agent import CustomerServiceAgent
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
            Product(
                id=2,
                name="小米14手机",
                description="性价比旗舰手机",
                price=3999.0,
                original_price=4299.0,
                category="手机",
                brand="小米",
                stock=20,
                rating=4.5,
            ),
            Product(
                id=3,
                name="蓝牙耳机",
                description="无线降噪耳机",
                price=299.0,
                original_price=399.0,
                category="配件",
                brand="小米",
                stock=50,
                rating=4.3,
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


# ── Mock LLM Client ──────────────────────────────────────


class MockLLMClient(LLMClient):
    """可控的 Mock LLM 客户端，用于 Agent 测试"""

    def __init__(self):
        self.chat_calls: list[list[Message]] = []  # 记录每次 chat 调用的 messages
        self.chat_with_tools_calls: list[tuple[list[Message], list[dict]]] = []
        self._chat_response = LLMResponse(content="")
        self._chat_with_tools_response = LLMResponse(content="")
        self._stream_chunks: list[str] = []

    def set_chat_response(self, response: LLMResponse):
        self._chat_response = response

    def set_chat_with_tools_response(self, response: LLMResponse):
        self._chat_with_tools_response = response

    async def chat(self, messages, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_calls.append(messages)
        return self._chat_response

    async def chat_stream(self, messages, temperature=0.7, max_tokens=None, **kwargs):
        self.chat_calls.append(messages)
        for chunk in self._stream_chunks:
            yield chunk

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


@pytest.fixture
def agent(config, seeded_session, mock_llm):
    return CustomerServiceAgent(
        config=config,
        session=seeded_session,
        llm_client=mock_llm,
    )


# ── Agent 初始化（Supervisor 图结构验证） ─────────────


class TestCustomerServiceAgentInit:
    """CustomerServiceAgent 初始化验证"""

    def test_agent_creates_graph(self, agent):
        """初始化后 graph 已编译"""
        assert agent.graph is not None

    def test_agent_has_supervisor_graph_nodes(self, agent):
        """graph 包含 Supervisor 预期节点"""
        nodes = {name for name, _ in agent.graph.nodes.items()}
        assert "extract_entities" in nodes
        assert "supervisor_routing" in nodes
        assert "synthesize" in nodes
        assert "execute_product" in nodes
        assert "execute_order" in nodes
        assert "execute_policy" in nodes

    def test_agent_has_supervisor_entry_point(self, agent):
        """入口点为 extract_entities（→ supervisor_routing）"""
        graph_info = agent.graph.get_graph()
        start_edges = [e for e in graph_info.edges if e[0] == "__start__"]
        assert len(start_edges) > 0
        target_nodes = {e[1] for e in start_edges}
        assert "extract_entities" in target_nodes

    def test_agent_has_synthesize_to_end(self):
        """synthesize → END"""
        from ecoagent.agent import build_supervisor_graph
        from tests.test_agent import MockLLMClient

        llm = MockLLMClient()
        graph = build_supervisor_graph(llm_client=llm)
        graph_info = graph.get_graph()
        synth_out_edges = [e for e in graph_info.edges if e[0] == "synthesize"]
        assert len(synth_out_edges) > 0
        targets = {e[1] for e in synth_out_edges}
        assert "__end__" in targets


# ── CustomerServiceAgent.chat() ─────────────────────────


class TestCustomerServiceAgentChat:
    """CustomerServiceAgent.chat() 高层接口验证"""

    @pytest.mark.asyncio
    async def test_chat_returns_string(self, agent, mock_llm):
        """chat() 返回字符串回复（general 走 LLM 路由 + LLM 回复）"""
        mock_llm.set_chat_response(LLMResponse(content="您好！"))
        response = await agent.chat("你好")
        assert isinstance(response, str)
        assert len(response) > 0

    @pytest.mark.asyncio
    async def test_chat_maintains_session(self, agent, mock_llm):
        """chat() 保持会话历史"""
        mock_llm._chat_response = LLMResponse(content="这是回复")
        await agent.chat("第一个问题")
        await agent.chat("第二个问题")

        # 检查会话历史
        history = agent.get_conversation_history()
        assert len(history) == 4
        assert history[0].content == "第一个问题"
        assert isinstance(history[0], HumanMessage)
        assert isinstance(history[1], AIMessage)
        assert history[2].content == "第二个问题"

    @pytest.mark.asyncio
    async def test_chat_handles_empty_input(self, agent, mock_llm):
        """空输入应抛出 ValueError"""
        with pytest.raises(ValueError, match="空"):
            await agent.chat("")

    @pytest.mark.asyncio
    async def test_chat_handles_whitespace_input(self, agent, mock_llm):
        """纯空白输入应抛出 ValueError"""
        with pytest.raises(ValueError):
            await agent.chat("   \n  ")
