"""测试 — LLM 抽象层接口"""

import json

import httpx
import pytest

from ecoagent.config import Config
from ecoagent.infra.llm import LLMClient, LLMResponse, Message, ToolCall, create_llm_client


# ── 辅助：模拟 OpenAI API 响应 ──────────────────────────────


def _mock_openai_response(content: str = "", finish_reason: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-mock",
            "object": "chat.completion",
            "created": 1677652288,
            "model": "gpt-4o-mini",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": finish_reason,
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
    )


_MOCK_CONFIG = Config(
    llm_api_key="sk-test",
    llm_base_url="https://api.example.com/v1",
    llm_model="gpt-4o-mini",
    llm_provider="openai",
)


def _capture_handler(captured: list[dict]):
    """返回一个 MockTransport handler，将请求 body 追加到 captured 列表。"""

    def handler(req: httpx.Request) -> httpx.Response:
        captured.append(json.loads(req.content))
        return _mock_openai_response()

    return handler


# ── Message 数据类 ─────────────────────────────────────────


class TestMessage:
    def test_create_user_message(self):
        msg = Message(role="user", content="你好")
        assert msg.role == "user"
        assert msg.content == "你好"

    def test_create_system_message(self):
        msg = Message(role="system", content="你是客服助手")
        assert msg.role == "system"
        assert msg.content == "你是客服助手"

    def test_create_assistant_message(self):
        msg = Message(role="assistant", content="你好！有什么可以帮助你的吗？")
        assert msg.role == "assistant"
        assert msg.content == "你好！有什么可以帮助你的吗？"


# ── LLMResponse 数据类 ────────────────────────────────────


class TestLLMResponse:
    def test_default_finish_reason_is_stop(self):
        resp = LLMResponse(content="回答")
        assert resp.content == "回答"
        assert resp.finish_reason == "stop"

    def test_with_optional_usage(self):
        resp = LLMResponse(
            content="回答",
            finish_reason="length",
            usage={"prompt_tokens": 10, "completion_tokens": 100},
        )
        assert resp.finish_reason == "length"
        assert resp.usage["completion_tokens"] == 100

    def test_content_can_be_none(self):
        resp = LLMResponse(content=None)
        assert resp.content is None


# ── 工厂函数 create_llm_client ─────────────────────────────


class TestCreateLLMClient:
    def test_create_returns_llm_client(self):
        client = create_llm_client(_MOCK_CONFIG)
        assert isinstance(client, LLMClient)

    def test_create_can_accept_http_client(self):
        transport = httpx.MockTransport(lambda _: _mock_openai_response(""))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)
        assert isinstance(client, LLMClient)


# ── LLMClient.chat() 接口契约 ──────────────────────────────


class TestLLMClientChat:
    """LLMClient.chat() 行为验证"""

    @pytest.mark.asyncio
    async def test_chat_returns_llm_response(self):
        """chat() 返回 LLMResponse 实例"""
        transport = httpx.MockTransport(
            lambda _: _mock_openai_response("你好！有什么可以帮助你的吗？")
        )
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        response = await client.chat([Message(role="user", content="你好")])

        assert isinstance(response, LLMResponse)
        assert response.content == "你好！有什么可以帮助你的吗？"
        assert response.finish_reason == "stop"

    @pytest.mark.asyncio
    async def test_chat_honors_model_in_config(self):
        """chat() 发送请求中的 model 字段来自 Config"""
        captured: list[dict] = []
        transport = httpx.MockTransport(_capture_handler(captured))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        await client.chat([Message(role="user", content="hi")])

        assert captured[0]["model"] == "gpt-4o-mini"

    @pytest.mark.asyncio
    async def test_chat_sends_correct_messages_structure(self):
        """chat() 发送的 messages 结构正确"""
        captured: list[dict] = []
        transport = httpx.MockTransport(_capture_handler(captured))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        await client.chat(
            [
                Message(role="system", content="你是客服助手"),
                Message(role="user", content="我要退货"),
            ]
        )

        assert len(captured) == 1
        body = captured[0]
        assert body["model"] == "gpt-4o-mini"
        assert body["messages"] == [
            {"role": "system", "content": "你是客服助手"},
            {"role": "user", "content": "我要退货"},
        ]

    @pytest.mark.asyncio
    async def test_chat_overrides_temperature(self):
        """chat() 支持透传 temperature 参数"""
        captured: list[dict] = []
        transport = httpx.MockTransport(_capture_handler(captured))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        await client.chat([Message(role="user", content="hi")], temperature=0.2)

        assert captured[0]["temperature"] == 0.2

    @pytest.mark.asyncio
    async def test_chat_api_error_raises(self):
        """API 返回错误状态码时应抛出异常"""

        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})

        transport = httpx.MockTransport(handler)
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        with pytest.raises(Exception):
            await client.chat([Message(role="user", content="hi")])

    @pytest.mark.asyncio
    async def test_chat_with_empty_messages(self):
        """空消息列表应抛出异常"""
        transport = httpx.MockTransport(lambda _: _mock_openai_response())
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        with pytest.raises(ValueError, match="messages"):
            await client.chat([])


# ── ToolCall 数据类 ──────────────────────────────────────


class TestToolCall:
    def test_create_tool_call(self):
        tc = ToolCall(
            id="call_1",
            function={"name": "get_weather", "arguments": '{"city": "北京"}'},
        )
        assert tc.id == "call_1"
        assert tc.function["name"] == "get_weather"
        assert tc.type == "function"


class TestLLMResponseWithTools:
    def test_response_with_tool_calls(self):
        tcs = [ToolCall(id="call_1", function={"name": "get_weather"})]
        resp = LLMResponse(content=None, tool_calls=tcs, finish_reason="tool_calls")
        assert resp.content is None
        assert resp.tool_calls is not None
        assert len(resp.tool_calls) == 1
        assert resp.tool_calls[0].function["name"] == "get_weather"

    def test_response_default_no_tool_calls(self):
        resp = LLMResponse(content="hi")
        assert resp.tool_calls is None


# ── 辅助：SSE 流式响应 ──────────────────────────────────


def _mock_sse_response(text_chunks: list[str]) -> httpx.Response:
    """构建模拟的 SSE 流式响应体。"""
    lines: list[str] = []
    for i, chunk in enumerate(text_chunks):
        if i == 0:
            lines.append(
                'data: {"id":"cmpl-mock","object":"chat.completion.chunk",'
                '"choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}]}'
            )
        chunk_body = json.dumps(
            {
                "id": "cmpl-mock",
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": chunk},
                        "finish_reason": None,
                    }
                ],
            }
        )
        lines.append(f"data: {chunk_body}")
    # 结束标记
    lines.append(
        'data: {"id":"cmpl-mock","object":"chat.completion.chunk",'
        '"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}'
    )
    lines.append("data: [DONE]")
    return httpx.Response(200, text="\n\n".join(lines) + "\n\n")


# ── LLMClient.chat_stream() 接口契约 ────────────────────


class TestLLMClientChatStream:
    """LLMClient.chat_stream() 行为验证"""

    @pytest.mark.asyncio
    async def test_chat_stream_yields_strings(self):
        """chat_stream() 逐段产出字符串"""
        transport = httpx.MockTransport(lambda _: _mock_sse_response(["今天", "天气", "不错"]))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        collected = []
        async for chunk in client.chat_stream([Message(role="user", content="天气？")]):
            collected.append(chunk)

        assert collected == ["今天", "天气", "不错"]

    @pytest.mark.asyncio
    async def test_chat_stream_empty_messages_raises(self):
        """空消息列表应抛出异常"""
        transport = httpx.MockTransport(lambda _: _mock_sse_response([]))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        with pytest.raises(ValueError, match="messages"):
            async for _ in client.chat_stream([]):
                pass


# ── LLMClient.chat_with_tools() 接口契约 ────────────────


def _mock_tool_call_response(
    tool_name: str = "get_weather", arguments: str = '{"city":"北京"}'
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-mock-tc",
            "object": "chat.completion",
            "created": 1677652288,
            "model": "gpt-4o-mini",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_mock_1",
                                "type": "function",
                                "function": {"name": tool_name, "arguments": arguments},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        },
    )


_SAMPLE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "获取天气信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "城市名称"},
                },
                "required": ["city"],
            },
        },
    },
]


class TestLLMClientChatWithTools:
    """LLMClient.chat_with_tools() 行为验证"""

    @pytest.mark.asyncio
    async def test_chat_with_tools_sends_tools_param(self):
        """chat_with_tools() 发送 tools 参数"""
        captured: list[dict] = []
        transport = httpx.MockTransport(_capture_handler(captured))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        await client.chat_with_tools(
            [Message(role="user", content="北京天气？")],
            tools=_SAMPLE_TOOLS,
        )

        assert captured[0]["tools"] == _SAMPLE_TOOLS

    @pytest.mark.asyncio
    async def test_chat_with_tools_returns_tool_calls(self):
        """模型选择工具调用时返回 ToolCall 列表"""
        transport = httpx.MockTransport(lambda _: _mock_tool_call_response())
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        response = await client.chat_with_tools(
            [Message(role="user", content="北京天气？")],
            tools=_SAMPLE_TOOLS,
        )

        assert response.content is None
        assert response.finish_reason == "tool_calls"
        assert response.tool_calls is not None
        assert len(response.tool_calls) == 1
        assert response.tool_calls[0].function["name"] == "get_weather"
        assert response.tool_calls[0].type == "function"

    @pytest.mark.asyncio
    async def test_chat_with_tools_empty_messages_raises(self):
        """空消息列表应抛出异常"""
        transport = httpx.MockTransport(lambda _: _mock_tool_call_response())
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        with pytest.raises(ValueError, match="messages"):
            await client.chat_with_tools([], tools=_SAMPLE_TOOLS)

    @pytest.mark.asyncio
    async def test_chat_with_tools_streaming_false_by_default(self):
        """chat_with_tools() 默认 stream=False"""
        captured: list[dict] = []
        transport = httpx.MockTransport(_capture_handler(captured))
        http_client = httpx.AsyncClient(transport=transport)
        client = create_llm_client(_MOCK_CONFIG, http_client=http_client)

        await client.chat_with_tools(
            [Message(role="user", content="天气？")],
            tools=_SAMPLE_TOOLS,
        )

        assert captured[0].get("stream") is not True


# ── LLMClient.count_tokens() 接口契约 ───────────────────


class TestLLMClientCountTokens:
    """LLMClient.count_tokens() 行为验证"""

    def test_count_tokens_returns_positive_int(self):
        count = _make_client().count_tokens("你好世界")
        assert isinstance(count, int)
        assert count > 0

    def test_count_tokens_empty_string(self):
        count = _make_client().count_tokens("")
        assert count == 0

    def test_count_tokens_longer_text_higher_count(self):
        client = _make_client()
        short = client.count_tokens("你好")
        long_ = client.count_tokens("你好，请问今天天气怎么样？我想出去走走。")
        assert long_ >= short


def _make_client() -> LLMClient:
    """返回无需网络的测试用客户端（不计 token 时不需要 HTTP）。"""
    return create_llm_client(_MOCK_CONFIG)
