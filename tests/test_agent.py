"""测试 — Agent 层（CustomerServiceAgent + LangGraph 图）"""

from __future__ import annotations

import pytest
import pytest_asyncio
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ecoagent.agent import CustomerServiceAgent
from ecoagent.config import Config
from ecoagent.data.models import Base, Order, Product
from ecoagent.infra.llm import LLMClient, LLMResponse, Message, ToolCall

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


# ── Agent 初始化 ────────────────────────────────────────


class TestCustomerServiceAgentInit:
    """CustomerServiceAgent 初始化验证"""

    def test_agent_creates_graph(self, agent):
        """初始化后 graph 已编译"""
        assert agent.graph is not None

    def test_agent_has_graph_nodes(self, agent):
        """graph 包含预期节点"""
        nodes = {name for name, _ in agent.graph.nodes.items()}
        assert "call_llm" in nodes
        assert "execute_tools" in nodes

    def test_agent_has_entry_point(self, agent):
        """入口点为 call_llm"""
        # CompiledStateGraph 的 entry 边从 start 到 call_llm
        graph_info = agent.graph.get_graph()
        # 验证 call_llm 是起始节点（graph 包含从 __start__ 到 call_llm 的边）
        start_edges = [e for e in graph_info.edges if e[0] == "__start__"]
        assert len(start_edges) > 0
        target_nodes = {e[1] for e in start_edges}
        assert "call_llm" in target_nodes

    def test_agent_has_conditional_edge(self, agent):
        """call_llm → execute_tools 或 END 的条件边"""
        graph_info = agent.graph.get_graph()
        # call_llm 是一个分支节点（有条件边连接到多个目标）
        call_llm_out_edges = [e for e in graph_info.edges if e[0] == "call_llm"]
        # 应有从 call_llm 出发的边
        assert len(call_llm_out_edges) > 0
        targets = {e[1] for e in call_llm_out_edges}
        # 应连接到 execute_tools 或 END
        assert "execute_tools" in targets or "__end__" in targets


# ── call_llm Node ───────────────────────────────────────


class TestCallLLMNode:
    """call_llm node 行为验证"""

    @pytest.mark.asyncio
    async def test_call_llm_sends_messages_to_llm(self, agent, mock_llm):
        """call_llm 将 HumanMessage 提交给 LLM"""
        state = {"messages": [HumanMessage(content="你好，有什么手机？")]}
        mock_llm.set_chat_with_tools_response(LLMResponse(content="您好！欢迎咨询！"))

        await agent.call_llm(state)

        assert len(mock_llm.chat_with_tools_calls) == 1
        sent_messages = mock_llm.chat_with_tools_calls[0][0]
        assert len(sent_messages) >= 1
        # 其中一个消息应包含用户的问题
        contents = {m.content for m in sent_messages}
        assert "你好，有什么手机？" in contents

    @pytest.mark.asyncio
    async def test_call_llm_passes_tool_definitions(self, agent, mock_llm):
        """call_llm 将 TOOL_DEFINITIONS 传给 LLM"""
        state = {"messages": [HumanMessage(content="查一下订单")]}

        mock_llm.set_chat_with_tools_response(LLMResponse(content="好的"))
        await agent.call_llm(state)

        sent_tools = mock_llm.chat_with_tools_calls[0][1]
        assert len(sent_tools) > 0
        assert sent_tools[0]["type"] == "function"
        names = {t["function"]["name"] for t in sent_tools}
        assert "search_products" in names
        assert "get_order_status" in names
        assert "cancel_order" in names

    @pytest.mark.asyncio
    async def test_call_llm_returns_aimessage(self, agent, mock_llm):
        """call_llm 将 LLM 回复转换为 AIMessage 加入 messages"""
        state = {"messages": [HumanMessage(content="你好")]}
        mock_llm.set_chat_with_tools_response(LLMResponse(content="您好！我是客服助手"))

        result = await agent.call_llm(state)
        assert "messages" in result
        last_msg = result["messages"][-1]
        assert isinstance(last_msg, AIMessage)
        assert last_msg.content == "您好！我是客服助手"

    @pytest.mark.asyncio
    async def test_call_llm_with_tool_calls(self, agent, mock_llm):
        """LLM 返回 tool_calls 时，AIMessage 包含 tool_calls"""
        state = {"messages": [HumanMessage(content="搜索华为手机")]}
        mock_llm.set_chat_with_tools_response(
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="call_abc123",
                        function={"name": "search_products", "arguments": '{"keyword": "华为"}'},
                    )
                ],
                finish_reason="tool_calls",
            )
        )

        result = await agent.call_llm(state)
        last_msg = result["messages"][-1]
        assert isinstance(last_msg, AIMessage)
        assert last_msg.content == ""
        assert last_msg.tool_calls is not None
        assert len(last_msg.tool_calls) == 1
        assert last_msg.tool_calls[0]["name"] == "search_products"

    @pytest.mark.asyncio
    async def test_call_llm_preserves_history(self, agent, mock_llm):
        """call_llm 保留历史消息（在 graph 中通过 reducer 合并）"""
        state = {
            "messages": [
                HumanMessage(content="你好"),
                AIMessage(content="您好！"),
                HumanMessage(content="搜索手机"),
            ]
        }
        mock_llm.set_chat_with_tools_response(LLMResponse(content="好的，正在搜索"))

        result = await agent.call_llm(state)
        # Node 返回增量更新（新消息），graph 的 reducer 会合并
        msgs = result["messages"]
        assert len(msgs) == 1  # 仅返回新增的 AIMessage
        assert isinstance(msgs[-1], AIMessage)
        assert msgs[-1].content == "好的，正在搜索"


# ── execute_tools Node ──────────────────────────────────


class TestExecuteToolsNode:
    """execute_tools node 行为验证"""

    @pytest.mark.asyncio
    async def test_execute_search_products(self, agent, mock_llm):
        """执行 search_products 工具调用"""
        state = {
            "messages": [
                HumanMessage(content="搜索华为手机"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_1",
                            "name": "search_products",
                            "args": {"keyword": "华为"},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        assert "messages" in result
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert tool_msgs[0].tool_call_id == "call_1"
        # 应包含搜索结果
        assert "华为" in tool_msgs[0].content

    @pytest.mark.asyncio
    async def test_execute_get_product_detail(self, agent, mock_llm):
        """执行 get_product_detail 工具调用"""
        state = {
            "messages": [
                HumanMessage(content="查一下商品1"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_2",
                            "name": "get_product_detail",
                            "args": {"product_id": 1},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert "华为Mate50手机" in tool_msgs[0].content

    @pytest.mark.asyncio
    async def test_execute_get_order_status(self, agent, seeded_session, mock_llm):
        """执行 get_order_status 工具调用"""
        seeded_session.add(
            Order(
                order_no="ORD-TEST-1",
                user_id=1,
                product_id=1,
                quantity=1,
                total_price=6999.0,
                status="shipped",
            )
        )
        await seeded_session.flush()

        state = {
            "messages": [
                HumanMessage(content="查一下订单"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_3",
                            "name": "get_order_status",
                            "args": {"order_no": "ORD-TEST-1"},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert "shipped" in tool_msgs[0].content.lower()

    @pytest.mark.asyncio
    async def test_execute_get_user_orders(self, agent, seeded_session, mock_llm):
        """执行 get_user_orders 工具调用"""
        seeded_session.add_all(
            [
                Order(
                    order_no="U1-O1",
                    user_id=1,
                    product_id=1,
                    quantity=1,
                    total_price=6999.0,
                    status="pending",
                ),
            ]
        )
        await seeded_session.flush()

        state = {
            "messages": [
                HumanMessage(content="查我的订单"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_4",
                            "name": "get_user_orders",
                            "args": {"user_id": 1},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) >= 1
        assert "U1-O1" in tool_msgs[0].content

    @pytest.mark.asyncio
    async def test_execute_cancel_order(self, agent, seeded_session, mock_llm):
        """执行 cancel_order 工具调用"""
        seeded_session.add(
            Order(
                order_no="ORD-CANCEL",
                user_id=1,
                product_id=1,
                quantity=1,
                total_price=6999.0,
                status="pending",
            )
        )
        await seeded_session.flush()

        state = {
            "messages": [
                HumanMessage(content="取消订单"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_5",
                            "name": "cancel_order",
                            "args": {"order_no": "ORD-CANCEL"},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert "成功取消" in tool_msgs[0].content

    @pytest.mark.asyncio
    async def test_execute_multiple_tool_calls(self, agent, mock_llm):
        """一次返回多个工具调用时全部执行"""
        state = {
            "messages": [
                HumanMessage(content="搜索手机和耳机"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_6a",
                            "name": "search_products",
                            "args": {"keyword": "手机"},
                        },
                        {
                            "id": "call_6b",
                            "name": "search_products",
                            "args": {"keyword": "耳机"},
                        },
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 2

    @pytest.mark.asyncio
    async def test_execute_unknown_tool(self, agent, mock_llm):
        """未知工具名应返回错误 ToolMessage"""
        state = {
            "messages": [
                HumanMessage(content="做点什么"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_err",
                            "name": "nonexistent_tool",
                            "args": {},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert "错误" in tool_msgs[0].content or "未知" in tool_msgs[0].content

    @pytest.mark.asyncio
    async def test_execute_no_tool_calls_is_noop(self, agent, mock_llm):
        """当最新消息没有 tool_calls 时，execute_tools 返回空（graph reducer 会保留历史）"""
        state = {
            "messages": [
                HumanMessage(content="你好"),
                AIMessage(content="您好！"),
            ]
        }

        result = await agent.execute_tools(state)
        # Node 返回空增量，graph 的 reducer 会保留原始消息
        assert len(result["messages"]) == 0

    @pytest.mark.asyncio
    async def test_execute_get_user_membership(self, agent, seeded_session, mock_llm):
        """执行 get_user_membership 工具调用"""
        from ecoagent.data.models import User

        seeded_session.add(User(id=10, name="测试用户", level="gold"))
        await seeded_session.flush()

        state = {
            "messages": [
                HumanMessage(content="查一下我的会员"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_mem",
                            "name": "get_user_membership",
                            "args": {"user_id": 10},
                        }
                    ],
                ),
            ]
        }

        result = await agent.execute_tools(state)
        tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert "gold" in tool_msgs[0].content.lower()


# ── should_continue 条件路由 ─────────────────────────────


class TestShouldContinue:
    """should_continue 条件路由验证"""

    @pytest.mark.asyncio
    async def test_continue_when_tool_calls(self, agent):
        """有 tool_calls 时返回 "continue" """
        state = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "c1", "name": "search_products", "args": {"keyword": "华为"}}
                    ],
                )
            ]
        }
        result = agent.should_continue(state)
        assert result == "continue"

    @pytest.mark.asyncio
    async def test_end_when_no_tool_calls(self, agent):
        """没有 tool_calls 时返回 "end" """
        state = {
            "messages": [
                AIMessage(content="这是最终回复"),
            ]
        }
        result = agent.should_continue(state)
        assert result == "end"

    @pytest.mark.asyncio
    async def test_end_when_empty_tool_calls(self, agent):
        """tool_calls 为空列表时返回 "end" """
        state = {
            "messages": [
                AIMessage(content="回复", tool_calls=[]),
            ]
        }
        result = agent.should_continue(state)
        assert result == "end"


# ── 端到端图流程 ────────────────────────────────────────


class TestAgentGraphE2E:
    """完整的 Agent 图端到端验证"""

    @pytest.mark.asyncio
    async def test_graph_runs_text_response(self, agent, mock_llm):
        """纯文本回复流程：call_llm → END"""
        mock_llm.set_chat_with_tools_response(LLMResponse(content="您好！我是客服助手"))

        result = await agent.graph.ainvoke({"messages": [HumanMessage(content="你好")]})

        assert len(result["messages"]) >= 2
        last_msg = result["messages"][-1]
        assert isinstance(last_msg, AIMessage)
        assert last_msg.content == "您好！我是客服助手"

    @pytest.mark.asyncio
    async def test_graph_tool_call_loop(self, agent, mock_llm, seeded_session):
        """工具调用流程：call_llm → execute_tools → call_llm → END"""
        # 第一次调用 LLM → 返回 tool_call
        # 第二次调用 LLM → 返回最终回复
        mock_llm.set_chat_with_tools_response(
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="call_e2e",
                        function={"name": "get_product_detail", "arguments": '{"product_id": 1}'},
                    )
                ],
                finish_reason="tool_calls",
            )
        )

        # 执行完工具后，第二次 chat 调用
        async def chat_with_tools_side_effect(
            messages, tools, temperature=0.7, max_tokens=None, **kwargs
        ):
            # 记录调用
            mock_llm.chat_with_tools_calls.append((messages, tools))
            # 如果消息中有 ToolMessage，说明是第二轮（工具结果已返回）
            has_tool_result = any(
                m.content and ("华为Mate50" in m.content)
                for m in messages
                if hasattr(m, "content") and m.content
            )
            if has_tool_result:
                return LLMResponse(content="这是华为Mate50手机的信息")
            return LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="call_e2e",
                        function={"name": "get_product_detail", "arguments": '{"product_id": 1}'},
                    )
                ],
                finish_reason="tool_calls",
            )

        mock_llm.set_chat_with_tools_response = lambda r: None  # disable setter
        mock_llm.chat_with_tools = chat_with_tools_side_effect

        result = await agent.graph.ainvoke({"messages": [HumanMessage(content="查一下华为Mate50")]})

        last_msg = result["messages"][-1]
        assert isinstance(last_msg, AIMessage)
        assert "华为Mate50" in last_msg.content

    @pytest.mark.asyncio
    async def test_graph_preserves_conversation(self, agent, mock_llm):
        """多轮对话后图保留完整消息历史"""
        mock_llm.set_chat_with_tools_response(LLMResponse(content="这是第二轮回复"))

        result = await agent.graph.ainvoke(
            {
                "messages": [
                    HumanMessage(content="第一轮问题"),
                    AIMessage(content="第一轮回复"),
                    HumanMessage(content="第二轮问题"),
                ]
            }
        )

        assert len(result["messages"]) == 4
        assert result["messages"][-1].content == "这是第二轮回复"


# ── CustomerServiceAgent.chat() ─────────────────────────


class TestCustomerServiceAgentChat:
    """CustomerServiceAgent.chat() 高层接口验证"""

    @pytest.mark.asyncio
    async def test_chat_returns_string(self, agent, mock_llm):
        """chat() 返回字符串回复"""
        mock_llm.set_chat_with_tools_response(LLMResponse(content="您好！"))
        response = await agent.chat("你好")
        assert isinstance(response, str)
        assert response == "您好！"

    @pytest.mark.asyncio
    async def test_chat_maintains_session(self, agent, mock_llm):
        """chat() 保持会话历史"""
        mock_llm.set_chat_with_tools_response(LLMResponse(content="这是回复"))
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
