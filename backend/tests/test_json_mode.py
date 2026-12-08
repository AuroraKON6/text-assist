import json

import httpx
import pytest

from app.llm.base import LLMError
from app.llm.openai_provider import OpenAICompatibleProvider


def _ok(content='{"ok": true}', usage=None) -> httpx.Response:
    body: dict = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


def _make_provider(handler, policy: str) -> OpenAICompatibleProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return OpenAICompatibleProvider(
        base_url="https://api.test/v1",
        api_key="sk-test-key",
        model="test-model",
        timeout_seconds=5.0,
        json_mode_policy=policy,
        client=client,
    )


async def test_strict_always_sends_response_format():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return _ok()

    provider = _make_provider(handler, "strict")
    await provider.complete(system="s", user="u", json_mode=True)
    await provider.complete(system="s", user="u", json_mode=True)
    assert len(bodies) == 2
    assert all("response_format" in body for body in bodies)


async def test_off_never_sends_response_format():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return _ok()

    provider = _make_provider(handler, "off")
    await provider.complete(system="s", user="u", json_mode=True)
    await provider.complete(system="s", user="u", json_mode=True)
    assert len(bodies) == 2
    assert all("response_format" not in body for body in bodies)


async def test_auto_sends_response_format_by_default():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return _ok()

    provider = _make_provider(handler, "auto")
    await provider.complete(system="s", user="u", json_mode=True)
    assert "response_format" in bodies[0]


async def test_auto_degrades_once_on_explicit_response_format_400():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        if len(bodies) == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "response_format is not supported by this model"
                    }
                },
            )
        return _ok()

    provider = _make_provider(handler, "auto")
    result = await provider.complete(system="s", user="u", json_mode=True)
    assert result == '{"ok": true}'
    assert len(bodies) == 2
    assert "response_format" in bodies[0]
    assert "response_format" not in bodies[1]

    # 已降级后，后续调用不再发送 response_format，也不再触发400
    await provider.complete(system="s", user="u", json_mode=True)
    assert len(bodies) == 3
    assert "response_format" not in bodies[2]


async def test_auto_does_not_degrade_on_auth_400():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(
            400, json={"error": {"message": "Invalid API key provided"}}
        )

    provider = _make_provider(handler, "auto")
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u", json_mode=True)
    assert calls["count"] == 1  # 认证类400不降级、不重试


async def test_auto_does_not_degrade_on_balance_400():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(
            400, json={"error": {"message": "Insufficient balance to run the model"}}
        )

    provider = _make_provider(handler, "auto")
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u", json_mode=True)
    assert calls["count"] == 1


async def test_auto_does_not_degrade_on_generic_400():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": {"message": "bad temperature"}})

    provider = _make_provider(handler, "auto")
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u", json_mode=True)
    assert calls["count"] == 1


async def test_401_raises_without_retry():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(401, json={"error": {"message": "unauthorized"}})

    provider = _make_provider(handler, "auto")
    with pytest.raises(LLMError):
        await provider.complete(system="s", user="u", json_mode=True)
    assert calls["count"] == 1


async def test_usage_recorded_when_present():
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok(
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        )

    provider = _make_provider(handler, "auto")
    await provider.complete(system="s", user="u")
    assert provider.usage_available is True
    assert provider.usage == {
        "input_tokens": 10,
        "output_tokens": 5,
        "total_tokens": 15,
    }


async def test_usage_absent_still_works():
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok()

    provider = _make_provider(handler, "auto")
    result = await provider.complete(system="s", user="u")
    assert result == '{"ok": true}'
    assert provider.usage_available is False
    assert provider.usage == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
