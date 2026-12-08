import json

import httpx

from app.llm.anthropic_provider import AnthropicProvider
from app.llm.mock_provider import MockProvider
from app.llm.openai_provider import OpenAICompatibleProvider


def _ok(content='{"ok": true}') -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}}]}
    )


def _make_openai(handler) -> OpenAICompatibleProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return OpenAICompatibleProvider(
        base_url="https://api.test/v1",
        api_key="sk-test-key",
        model="test-model",
        timeout_seconds=5.0,
        client=client,
    )


def _make_anthropic(handler) -> AnthropicProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return AnthropicProvider(
        base_url="https://api.test/apps/anthropic",
        api_key="sk-test-key",
        model="test-model",
        timeout_seconds=5.0,
        client=client,
    )


async def test_thinking_auto_sends_no_enable_thinking():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return _ok()

    provider = _make_openai(handler)
    await provider.complete(system="s", user="u", enable_thinking=None)
    assert "enable_thinking" not in bodies[0]


async def test_thinking_on_sends_true():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return _ok()

    provider = _make_openai(handler)
    await provider.complete(system="s", user="u", enable_thinking=True)
    assert bodies[0]["enable_thinking"] is True


async def test_thinking_off_sends_false():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return _ok()

    provider = _make_openai(handler)
    await provider.complete(system="s", user="u", enable_thinking=False)
    assert bodies[0]["enable_thinking"] is False


async def test_anthropic_never_sends_enable_thinking():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": '{"ok": true}'}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    provider = _make_anthropic(handler)
    # 即使显式传入，Anthropic 请求体也不得出现 enable_thinking
    await provider.complete(system="s", user="u", enable_thinking=True)
    await provider.complete(system="s", user="u", enable_thinking=False)
    for body in bodies:
        assert "enable_thinking" not in body


async def test_mock_accepts_enable_thinking():
    provider = MockProvider()
    user = "智能审校\n<article>\n干净的稿件。\n</article>"
    result = await provider.complete(system="s", user=user, enable_thinking=True)
    assert json.loads(result)["summary"]["issueCount"] == 0


def test_resolve_thinking_per_task(monkeypatch):
    from app.config import get_settings
    from app.services import llm_runner

    monkeypatch.setenv("LLM_AUDIT_THINKING", "auto")
    monkeypatch.setenv("LLM_POLISH_THINKING", "off")
    monkeypatch.setenv("LLM_ADAPT_THINKING", "on")
    monkeypatch.setenv("LLM_REPAIR_THINKING", "off")
    get_settings.cache_clear()
    llm_runner.set_thinking_override(None)
    try:
        assert llm_runner.resolve_thinking("audit") == ("auto", None)
        assert llm_runner.resolve_thinking("polish") == ("off", False)
        assert llm_runner.resolve_thinking("adapt") == ("on", True)
        # repair 固定使用 repair 配置，不受评测覆盖影响
        assert llm_runner.resolve_thinking("repair") == ("off", False)
    finally:
        get_settings.cache_clear()


def test_repair_ignores_eval_override(monkeypatch):
    from app.config import get_settings
    from app.services import llm_runner

    monkeypatch.setenv("LLM_REPAIR_THINKING", "off")
    get_settings.cache_clear()
    llm_runner.set_thinking_override("on")
    try:
        assert llm_runner.resolve_thinking("repair") == ("off", False)
        # 非 repair 任务受覆盖影响
        assert llm_runner.resolve_thinking("audit") == ("on", True)
    finally:
        llm_runner.set_thinking_override(None)
        get_settings.cache_clear()


def test_invalid_thinking_value_falls_back_to_auto(monkeypatch):
    from app.config import get_settings
    from app.services import llm_runner

    monkeypatch.setenv("LLM_AUDIT_THINKING", "banana")
    get_settings.cache_clear()
    llm_runner.set_thinking_override(None)
    try:
        assert llm_runner.resolve_thinking("audit") == ("auto", None)
    finally:
        get_settings.cache_clear()
