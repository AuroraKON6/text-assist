import json

import httpx
import pytest

from app.llm.base import LLMError
from app.llm.openai_provider import OpenAICompatibleProvider


def _ok(content='{"ok": true}') -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}}]}
    )


def _make_provider(handler) -> OpenAICompatibleProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return OpenAICompatibleProvider(
        base_url="https://api.test/v1",
        api_key="sk-test-key",
        model="test-model",
        timeout_seconds=5.0,
        json_mode_policy="auto",
        client=client,
    )


async def test_read_timeout_single_request():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("read timed out")

    provider = _make_provider(handler)
    with pytest.raises(LLMError) as excinfo:
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1
    # 错误信息不得包含URL、Key或响应正文
    message = str(excinfo.value)
    assert "api.test" not in message
    assert "sk-test-key" not in message


async def test_write_timeout_single_request():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.WriteTimeout("write timed out")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1


async def test_connect_timeout_max_two_requests():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ConnectTimeout("connect timed out")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 2


async def test_pool_timeout_max_two_requests():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.PoolTimeout("pool timed out")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 2


async def test_connect_error_max_two_requests():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ConnectError("connection refused")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 2


async def test_5xx_max_two_requests():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(503, text="unavailable")

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 2


async def test_response_format_degrade_total_max_two():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        if len(bodies) == 1:
            return httpx.Response(
                400,
                json={"error": {"message": "response_format is not supported"}},
            )
        return _ok()

    provider = _make_provider(handler)
    result = await provider.complete(system="s", user="u", json_mode=True)
    assert result == '{"ok": true}'
    assert len(bodies) == 2  # 降级重试只发生一次，总请求不超过2次
    assert "response_format" in bodies[0]
    assert "response_format" not in bodies[1]


async def test_network_retry_then_rf_degrade_still_max_two():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            raise httpx.ConnectTimeout("connect timed out")
        return httpx.Response(
            400, json={"error": {"message": "response_format is not supported"}}
        )

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u", json_mode=True)
    # 网络重试与降级不得叠加出超过2次总请求
    assert calls["count"] == 2


async def test_auth_failure_no_retry():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(401, json={"error": {"message": "invalid key"}})

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1


async def test_generic_400_no_retry():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": {"message": "bad temperature"}})

    provider = _make_provider(handler)
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u")
    assert calls["count"] == 1


async def test_reasoning_content_not_returned_or_logged(caplog):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"ok": true}',
                            "reasoning_content": "SECRET_THOUGHTS",
                        }
                    }
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        )

    provider = _make_provider(handler)
    import logging

    with caplog.at_level(logging.INFO):
        result = await provider.complete(system="s", user="u")
    assert result == '{"ok": true}'  # 只返回content，不返回思考内容
    joined = "\n".join(record.getMessage() for record in caplog.records)
    assert "SECRET_THOUGHTS" not in joined
