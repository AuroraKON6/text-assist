import json

import httpx
import pytest

from app.config import get_settings
from app.llm.base import LLMAuthError
from app.llm.deepseek_provider import DeepSeekProvider
from app.llm.factory import (
    get_provider_for_task,
    get_thinking_for_task,
    is_bailian_url,
)
from app.llm.mock_provider import MockProvider

ALL_TASKS = [
    "audit", "polish", "adapt", "repair", "context_extract", "context_compact",
    "style_profile", "fact_extract", "entity_resolve", "section_summary",
    "global_consistency", "boundary_smoothing", "fact_verification",
    "style_drift_check", "longform_audit", "longform_polish", "longform_adapt",
]


def _enable_deepseek(monkeypatch):
    monkeypatch.setenv("USE_MOCK_LLM", "false")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    get_settings.cache_clear()


def _restore():
    get_settings.cache_clear()


def test_all_tasks_route_to_deepseek(monkeypatch):
    _enable_deepseek(monkeypatch)
    try:
        for task in ALL_TASKS:
            provider = get_provider_for_task(task)
            assert isinstance(provider, DeepSeekProvider), task
            assert provider._model == "deepseek-v4-flash", task
            assert not is_bailian_url(provider._base_url), task
    finally:
        _restore()


def test_no_task_routes_to_bailian(monkeypatch):
    _enable_deepseek(monkeypatch)
    try:
        for task in ALL_TASKS:
            provider = get_provider_for_task(task)
            assert "aliyuncs" not in provider._base_url
            assert "dashscope" not in provider._base_url
    finally:
        _restore()


def test_mock_does_not_require_key(monkeypatch):
    monkeypatch.setenv("USE_MOCK_LLM", "true")
    get_settings.cache_clear()
    try:
        assert isinstance(get_provider_for_task("audit"), MockProvider)
    finally:
        _restore()


def test_bailian_url_rejected(monkeypatch):
    monkeypatch.setenv("USE_MOCK_LLM", "false")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://dashscope.aliyuncs.com")
    get_settings.cache_clear()
    try:
        from app.llm.base import LLMError
        with pytest.raises(LLMError):
            get_provider_for_task("audit")
    finally:
        _restore()


def test_repair_thinking_off():
    assert get_thinking_for_task("repair") == "off"
    assert get_thinking_for_task("polish") == "off"
    assert get_thinking_for_task("adapt") == "off"


def _provider(thinking, handler):
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5)
    return DeepSeekProvider(
        base_url="https://api.deepseek.com", api_key="k", model="deepseek-v4-flash",
        thinking_mode=thinking, client=client,
    )


def _ok_handler(bodies):
    def handler(request):
        bodies.append(json.loads(request.read()))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"a":1}'}}]})
    return handler


def test_deepseek_on_sends_thinking_enabled():
    bodies = []
    p = _provider("on", _ok_handler(bodies))
    import asyncio
    asyncio.run(p.complete(system="s", user="u"))
    assert bodies[0]["thinking"] == {"type": "enabled"}
    assert "enable_thinking" not in bodies[0]


def test_deepseek_off_sends_thinking_disabled():
    bodies = []
    p = _provider("off", _ok_handler(bodies))
    import asyncio
    asyncio.run(p.complete(system="s", user="u"))
    assert bodies[0]["thinking"] == {"type": "disabled"}
    assert "enable_thinking" not in bodies[0]


def test_deepseek_auto_sends_no_thinking():
    bodies = []
    p = _provider("auto", _ok_handler(bodies))
    import asyncio
    asyncio.run(p.complete(system="s", user="u"))
    assert "thinking" not in bodies[0]
    assert "enable_thinking" not in bodies[0]


def test_deepseek_401_raises_auth_no_retry():
    calls = {"n": 0}
    def handler(request):
        calls["n"] += 1
        return httpx.Response(401, json={"error": "unauthorized"})
    p = _provider("auto", handler)
    import asyncio
    with pytest.raises(LLMAuthError):
        asyncio.run(p.complete(system="s", user="u"))
    assert calls["n"] == 1  # 401 不重试


def test_deepseek_preflight_401():
    def handler(request):
        return httpx.Response(401, json={"error": "unauthorized"})
    p = _provider("auto", handler)
    import asyncio
    with pytest.raises(LLMAuthError):
        asyncio.run(p.preflight())
