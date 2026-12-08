import httpx
import pytest

from app.llm.base import LLMError
from app.llm.openai_provider import OpenAICompatibleProvider


def _ok_response(content: str = '{"ok": true}') -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
    )


def _make_provider(handler) -> OpenAICompatibleProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return OpenAICompatibleProvider(
        base_url="https://api.test/v1",
        api_key="sk-test-key",
        model="test-model",
        timeout_seconds=5.0,
        client=client,
    )


async def test_complete_success():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-test-key"
        body = request.read()
        assert b"sk-test-key" not in body
        return _ok_response("你好")

    provider = _make_provider(handler)
    result = await provider.complete(system="s", user="u")
    assert result == "你好"


async def test_complete_retries_once_on_500():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, text="boom")
        return _ok_response("恢复成功")

    provider = _make_provider(handler)
    result = await provider.complete(system="s", user="u")
    assert result == "恢复成功"
    assert calls["count"] == 2


async def test_complete_fails_after_one_retry():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(500, text="boom")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 2  # 初始一次 + 重试一次，不再更多


async def test_complete_no_retry_on_4xx():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(401, text="unauthorized")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1


async def test_complete_network_error_retries_then_raises():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ConnectError("connection refused")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 2


async def test_complete_timeout_no_retry():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("read timed out")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1  # ReadTimeout 可能已被上游计费，禁止自动重试
