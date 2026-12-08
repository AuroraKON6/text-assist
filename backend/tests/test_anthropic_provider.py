import json

import httpx
import pytest

from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMError


def _ok(content='{"ok": true}', usage=None) -> httpx.Response:
    body: dict = {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": content}],
    }
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


def _make_provider(handler) -> AnthropicProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return AnthropicProvider(
        base_url="https://api.test/apps/anthropic",
        api_key="sk-test-key",
        model="test-model",
        timeout_seconds=5.0,
        client=client,
    )


async def test_request_shape_matches_anthropic_messages_api():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.read())
        return _ok()

    provider = _make_provider(handler)
    result = await provider.complete(system="SYS", user="USR", json_mode=True)
    assert result == '{"ok": true}'
    assert captured["url"] == "https://api.test/apps/anthropic/v1/messages"
    assert captured["headers"]["x-api-key"] == "sk-test-key"
    assert captured["headers"]["anthropic-version"]
    body = captured["body"]
    assert body["model"] == "test-model"
    assert body["system"] == "SYS"
    assert body["messages"] == [{"role": "user", "content": "USR"}]
    assert body["max_tokens"] > 0
    # Anthropic API 没有 response_format 参数，绝不能发送
    assert "response_format" not in body


async def test_retries_once_on_500():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, text="boom")
        return _ok()

    provider = _make_provider(handler)
    result = await provider.complete(system="s", user="u")
    assert result == '{"ok": true}'
    assert calls["count"] == 2


async def test_no_retry_on_4xx():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(401, json={"type": "error", "error": {"message": "auth"}})

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1


async def test_usage_recorded():
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok(usage={"input_tokens": 8, "output_tokens": 4})

    provider = _make_provider(handler)
    await provider.complete(system="s", user="u")
    assert provider.usage_available is True
    assert provider.usage == {"input_tokens": 8, "output_tokens": 4, "total_tokens": 12}


async def test_unrecognized_structure_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")


def test_resolve_protocol():
    from app.llm.factory import resolve_protocol

    assert resolve_protocol("https://x/apps/anthropic", "auto") == "anthropic"
    assert resolve_protocol("https://x/compatible-mode/v1", "auto") == "openai"
    assert resolve_protocol("https://x/apps/anthropic", "openai") == "openai"
    assert resolve_protocol("https://x/compatible-mode/v1", "anthropic") == "anthropic"
    assert resolve_protocol("https://x/v1", "") == "openai"
