"""LLM provider factory. All model calls happen server-side only.

Round 11: all text tasks route to DeepSeek official (api.deepseek.com) via the
ModelRouter. Bailian / token-plan / dashscope domains are blocked and never
reachable from the default route. ``DEEPSEEK_*`` vars take priority; legacy
``LLM_*`` are read only for compatibility and must not point at Bailian.
"""
from __future__ import annotations

import os

from app.config import get_settings
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMError, LLMProvider
from app.llm.deepseek_provider import DeepSeekProvider
from app.llm.mock_provider import MockProvider
from app.llm.openai_provider import OpenAICompatibleProvider
from app.services import model_router

_provider: LLMProvider | None = None

_BAILIAN_DOMAINS = ("aliyuncs.com", "maas.aliyuncs.com")
_DEEPSEEK_DOMAINS = ("api.deepseek.com",)


def is_bailian_url(url: str) -> bool:
    lowered = (url or "").lower()
    return any(d in lowered for d in _BAILIAN_DOMAINS)


def is_deepseek_url(url: str) -> bool:
    lowered = (url or "").lower()
    return any(d in lowered for d in _DEEPSEEK_DOMAINS)


def get_thinking_for_task(task: str) -> str:
    settings = get_settings()
    mapping = {
        "audit": settings.deepseek_audit_thinking,
        "global_consistency": settings.deepseek_audit_thinking,
        "longform_audit": settings.deepseek_longform_audit_thinking,
        "longform_polish": settings.deepseek_longform_rewrite_thinking,
        "longform_adapt": settings.deepseek_longform_rewrite_thinking,
        "polish": settings.deepseek_polish_thinking,
        "adapt": settings.deepseek_adapt_thinking,
        "repair": settings.deepseek_repair_thinking,
    }
    return mapping.get(task, settings.deepseek_polish_thinking)


def _env_or(profile: dict, camel: str, snake: str, fallback: str) -> str:
    return os.environ.get(profile.get(camel) or profile.get(snake, ""), "") or fallback


class ProviderFactory:
    @staticmethod
    def from_profile(profile_id: str, task: str = "audit") -> LLMProvider:
        profile = model_router.get_profile(profile_id)
        if profile is None:
            raise LLMError(f"Profile 不存在: {profile_id}")
        ok, reason = model_router.validate_credential_binding(profile)
        if not ok:
            raise LLMError(f"凭据绑定校验失败: {reason}")
        settings = get_settings()
        vendor = profile.get("vendor", "")
        if vendor == "deepseek":
            base_url = _env_or(profile, "baseUrlEnv", "base_url_env", settings.deepseek_base_url)
            api_key = _env_or(profile, "apiKeyEnv", "api_key_env", settings.deepseek_api_key)
            model = _env_or(profile, "modelEnv", "model_env", settings.deepseek_model)
        else:  # aliyun_model_studio / generic openai
            base_url = _env_or(profile, "baseUrlEnv", "base_url_env", settings.bailian_base_url)
            api_key = _env_or(profile, "apiKeyEnv", "api_key_env", settings.bailian_api_key)
            model = _env_or(profile, "modelEnv", "model_env", settings.bailian_model)
        if not api_key:
            raise LLMError(f"缺少 {_env_or(profile, 'apiKeyEnv', 'api_key_env', '') or 'API Key'} 变量")
        style = profile.get("thinkingParameterStyle", "deepseek")
        if style == "deepseek":
            return DeepSeekProvider(
                base_url=base_url, api_key=api_key, model=model,
                timeout_seconds=float(profile.get("timeoutSeconds", 60)),
                json_mode_policy=profile.get("jsonMode", "auto"),
                thinking_mode=get_thinking_for_task(task),
                reasoning_effort=profile.get("reasoningEffort"),
            )
        # aliyun / generic: OpenAI-compatible with enable_thinking
        return OpenAICompatibleProvider(
            base_url=base_url, api_key=api_key, model=model,
            timeout_seconds=float(profile.get("timeoutSeconds", 60)),
            json_mode_policy=profile.get("jsonMode", "auto"),
        )


def get_provider_for_task(task: str) -> LLMProvider:
    """task -> route_snapshot -> profile -> Provider (or Mock / test override)."""
    if _provider is not None:
        return _provider
    settings = get_settings()
    if settings.use_mock_llm or settings.llm_provider == "mock":
        return MockProvider()
    snapshot = model_router.route_snapshot()
    profile_id = model_router.profile_for_task(task, snapshot) or "deepseek_v4_flash_audit"
    return ProviderFactory.from_profile(profile_id, task)


def resolve_protocol(base_url: str, protocol: str) -> str:
    """Resolve the wire protocol: openai | anthropic.

    ``auto`` infers from the base URL so that both OpenAI-compatible
    (``.../compatible-mode/v1``) and Anthropic (``.../apps/anthropic``)
    gateways work without extra configuration.
    """
    normalized = (protocol or "auto").lower()
    if normalized in ("openai", "anthropic"):
        return normalized
    return "anthropic" if "anthropic" in base_url.lower() else "openai"


def get_provider() -> LLMProvider:
    global _provider
    if _provider is not None:
        return _provider

    settings = get_settings()
    if settings.use_mock_llm or settings.llm_provider == "mock":
        _provider = MockProvider()
        return _provider

    if settings.llm_provider == "openai_compatible":
        if not settings.llm_base_url or not settings.llm_api_key or not settings.llm_model:
            raise LLMError(
                "LLM配置不完整：请设置 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL，"
                "或将 USE_MOCK_LLM 设为 true"
            )
        protocol = resolve_protocol(settings.llm_base_url, settings.llm_protocol)
        if protocol == "anthropic":
            _provider = AnthropicProvider(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        else:
            _provider = OpenAICompatibleProvider(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                timeout_seconds=settings.llm_timeout_seconds,
                json_mode_policy=settings.llm_json_mode,
            )
        return _provider

    raise LLMError(f"不支持的 LLM_PROVIDER: {settings.llm_provider}")


def set_provider(provider: LLMProvider | None) -> None:
    """Override the provider (used by tests)."""
    global _provider
    _provider = provider


def reset_provider() -> None:
    global _provider
    _provider = None
