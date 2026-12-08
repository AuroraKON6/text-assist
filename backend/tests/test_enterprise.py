from fastapi.testclient import TestClient

from app.llm.adapters import (
    VENDOR_BAILIAN,
    VENDOR_DEEPSEEK,
    VENDOR_GENERIC,
    build_request_extras,
)
from app.prompts import composer
from app.services import model_router


def test_adapter_deepseek_official_thinking_on():
    extras = build_request_extras(VENDOR_DEEPSEEK, True, temperature=0.2)
    assert extras["thinking"] == {"type": "enabled"}
    assert extras["reasoning_effort"] == "high"
    assert "temperature" not in extras  # 思考模式不发送采样参数
    assert "enable_thinking" not in extras


def test_adapter_deepseek_official_thinking_off():
    extras = build_request_extras(VENDOR_DEEPSEEK, False, temperature=0.2)
    assert extras["thinking"] == {"type": "disabled"}
    assert extras["temperature"] == 0.2
    assert "enable_thinking" not in extras


def test_adapter_bailian_uses_enable_thinking():
    on = build_request_extras(VENDOR_BAILIAN, True)
    off = build_request_extras(VENDOR_BAILIAN, False)
    assert on["enable_thinking"] is True
    assert off["enable_thinking"] is False
    assert "thinking" not in on  # 两种参数不同时出现
    assert "temperature" not in on  # 思考模式不发送采样参数


def test_adapter_generic_no_nonstandard_params():
    extras = build_request_extras(VENDOR_GENERIC, True, temperature=0.2)
    assert "thinking" not in extras
    assert "enable_thinking" not in extras
    assert extras["temperature"] == 0.2


def test_composer_legacy_returns_base():

    # 默认 profile 为 legacy 时返回旧版基线
    assert composer.compose_system("audit")


def test_compose_enterprise_includes_layers():
    from app.config import get_settings

    get_settings.cache_clear()
    import os

    os.environ["PROMPT_PROFILE"] = "tv_enterprise_v1"
    get_settings.cache_clear()
    try:
        system = composer.compose_system("audit")
        assert "电视台" in system or "融媒体" in system
        assert "事实完整性" in system
        assert "版权" in system
        assert composer.prompt_version() == "tv-enterprise-v1.0"
    finally:
        os.environ["PROMPT_PROFILE"] = "legacy"
        get_settings.cache_clear()


def test_router_default_routes():
    snapshot = model_router.route_snapshot()
    assert snapshot.get("audit") == "deepseek_v4_flash_audit"
    assert snapshot.get("polish") == "deepseek_v4_flash_fast"
    assert snapshot.get("adapt") == "deepseek_v4_flash_fast"
    assert snapshot.get("repair") == "deepseek_v4_flash_repair"


def test_router_rejects_unknown_profile():
    ok, _ = model_router.validate_profile("no-such-profile")
    assert ok is False


def test_admin_default_disabled():
    from app.main import app

    client = TestClient(app)
    assert client.get("/api/admin/models").status_code == 404


def test_admin_requires_token_when_enabled(monkeypatch):
    monkeypatch.setenv("MODEL_ADMIN_ENABLED", "true")
    monkeypatch.setenv("MODEL_ADMIN_TOKEN", "secret-token")
    from app.config import get_settings

    get_settings.cache_clear()
    from app.main import create_app

    app = create_app()
    client = TestClient(app)
    # 未授权 -> 403
    assert client.get("/api/admin/models").status_code == 403
    # 授权 -> 200 且不含 Key/完整 Base URL
    resp = client.get("/api/admin/models", headers={"X-Model-Admin-Token": "secret-token"})
    assert resp.status_code == 200
    text = resp.text
    assert "secret-token" not in text
    get_settings.cache_clear()
