import json

import httpx
import pytest

from app.config import get_settings
from app.llm.base import LLMAuthError
from app.llm.deepseek_provider import DeepSeekProvider
from app.llm.factory import ProviderFactory
from app.llm.openai_provider import OpenAICompatibleProvider
from app.services import model_router

ALL_TASKS = [
    "audit", "polish", "adapt", "repair", "longform_audit", "longform_polish",
    "longform_adapt", "context_extract", "global_consistency",
]


def _set_keys(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dk-test")
    monkeypatch.setenv("BAILIAN_API_KEY", "bk-test")
    get_settings.cache_clear()


def _restore():
    get_settings.cache_clear()


def test_deepseek_and_bailian_use_separate_keys(monkeypatch):
    _set_keys(monkeypatch)
    try:
        d = ProviderFactory.from_profile("deepseek_v4_flash_audit", "audit")
        b = ProviderFactory.from_profile("bailian_text", "audit")
        assert d._api_key == "dk-test"
        assert b._api_key == "bk-test"
        assert "deepseek" in d._base_url
        assert "aliyuncs" in b._base_url
    finally:
        _restore()


def test_cross_binding_rejected():
    deepseek_with_bailian_key = {
        "vendor": "deepseek", "apiKeyEnv": "BAILIAN_API_KEY",
        "baseUrlEnv": "DEEPSEEK_BASE_URL",
    }
    ok, _ = model_router.validate_credential_binding(deepseek_with_bailian_key)
    assert ok is False
    bailian_with_deepseek_key = {
        "vendor": "aliyun_model_studio", "apiKeyEnv": "DEEPSEEK_API_KEY",
        "baseUrlEnv": "BAILIAN_BASE_URL",
    }
    ok2, _ = model_router.validate_credential_binding(bailian_with_deepseek_key)
    assert ok2 is False


def test_default_routes_all_deepseek():
    routes = model_router.route_snapshot()
    for task in ALL_TASKS:
        assert (routes.get(task) or "").startswith("deepseek"), task


def test_bailian_profile_present_and_switchable():
    profile = model_router.get_profile("bailian_text")
    assert profile is not None
    assert profile.get("enabled") is True
    # 仅因缺少 Key 而不能启用，不是不存在/禁用
    ok, reason = model_router.validate_profile("bailian_text")
    assert ok is False and "BAILIAN_API_KEY" in reason


def test_switch_all_bailian_without_key_keeps_routes(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dk-test")
    monkeypatch.delenv("BAILIAN_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        before = model_router.route_snapshot()
        ok, _ = model_router.switch_all("bailian")
        assert ok is False
        assert model_router.route_snapshot() == before  # 旧路由不变
    finally:
        _restore()


def test_switch_all_deepseek_atomic(monkeypatch):
    _set_keys(monkeypatch)
    try:
        ok, _ = model_router.switch_all("deepseek")
        assert ok is True
        routes = model_router.route_snapshot()
        assert all(v.startswith("deepseek") for v in routes.values())
    finally:
        _restore()


def test_rollback_creates_new_version(monkeypatch):
    _set_keys(monkeypatch)
    try:
        v0 = model_router.current_route_version()
        model_router.switch_all("deepseek")
        v1 = model_router.current_route_version()
        assert v1 == v0 + 1
        ok, _ = model_router.rollback()
        assert ok is True
        v2 = model_router.current_route_version()
        assert v2 == v1 + 1  # 回滚生成新版本，不删除历史
    finally:
        _restore()


def test_snapshot_immutable_across_switch(monkeypatch):
    _set_keys(monkeypatch)
    try:
        snap_before = model_router.snapshot_for_task("audit")
        model_router.set_route("audit", "deepseek_v4_flash_fast")
        snap_after = model_router.snapshot_for_task("audit")
        assert snap_before["profileId"] != snap_after["profileId"]
        assert snap_before["profileId"] == "deepseek_v4_flash_audit"
    finally:
        _restore()


def test_history_has_no_key(monkeypatch):
    _set_keys(monkeypatch)
    try:
        model_router.switch_all("deepseek")
        text = json.dumps(model_router.history())
        assert "dk-test" not in text
        assert "bk-test" not in text
    finally:
        _restore()


def test_bailian_uses_enable_thinking_not_thinking_object():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.read()))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"a":1}'}}]})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5)
    p = OpenAICompatibleProvider(
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key="bk", model="qwen", client=client,
    )
    import asyncio
    asyncio.run(p.complete(system="s", user="u", enable_thinking=True))
    assert bodies[0].get("enable_thinking") is True
    assert "thinking" not in bodies[0]


def test_deepseek_preflight_401_stops():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(401, json={"error": "unauthorized"})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, timeout=5)
    p = DeepSeekProvider(base_url="https://api.deepseek.com", api_key="k",
                         model="deepseek-v4-flash", client=client)
    import asyncio
    with pytest.raises(LLMAuthError):
        asyncio.run(p.preflight())
    assert calls["n"] == 1


def test_business_request_ignores_provider_fields():
    from app.schemas import AuditRequest
    req = AuditRequest(content="x", model="evil", provider="evil", profileId="evil")
    assert not hasattr(req, "model") or getattr(req, "model", None) in (None,)
    assert req.content == "x"


def test_admin_models_requires_token(monkeypatch):
    monkeypatch.setenv("MODEL_ADMIN_ENABLED", "true")
    monkeypatch.setenv("MODEL_ADMIN_TOKEN", "tok")
    get_settings.cache_clear()
    from fastapi.testclient import TestClient

    from app.main import create_app
    app = create_app()
    client = TestClient(app)
    try:
        assert client.get("/api/admin/models/profiles").status_code == 403
        ok = client.get(
            "/api/admin/models/profiles", headers={"X-Model-Admin-Token": "tok"}
        )
        assert ok.status_code == 200
        assert "dk-test" not in ok.text and "bk-test" not in ok.text
    finally:
        _restore()
