"""Model capability adapters.

Different vendors expose thinking mode differently and must never receive two
conflicting parameters:

- DeepSeek official OpenAI API: ``{"thinking": {"type": enabled|disabled}}``
  plus ``reasoning_effort`` when enabled.
- Aliyun Bailian DeepSeek-compatible API: ``{"enable_thinking": true|false}``.
- Generic OpenAI-compatible: no non-standard thinking parameter.

In DeepSeek thinking mode we must NOT send temperature/top_p/presence_penalty/
frequency_penalty.
"""
from __future__ import annotations

from dataclasses import dataclass

VENDOR_DEEPSEEK = "deepseek_official"
VENDOR_BAILIAN = "aliyun_model_studio"
VENDOR_GENERIC = "generic"

_SAMPLING_KEYS = ("temperature", "top_p", "presence_penalty", "frequency_penalty")


@dataclass
class ModelCapabilities:
    vendor: str = VENDOR_GENERIC
    thinking_param: str = "none"  # "thinking" | "enable_thinking" | "none"


def capabilities_for(vendor: str) -> ModelCapabilities:
    if vendor == VENDOR_DEEPSEEK:
        return ModelCapabilities(vendor=vendor, thinking_param="thinking")
    if vendor == VENDOR_BAILIAN:
        return ModelCapabilities(vendor=vendor, thinking_param="enable_thinking")
    return ModelCapabilities(vendor=VENDOR_GENERIC, thinking_param="none")


def build_request_extras(
    vendor: str,
    thinking_on: bool,
    reasoning_effort: str = "high",
    temperature: float | None = 0.2,
) -> dict:
    """Return extra payload fields for the vendor. Never both thinking params."""
    caps = capabilities_for(vendor)
    extras: dict = {}
    if caps.thinking_param == "thinking":
        if thinking_on:
            extras["thinking"] = {"type": "enabled"}
            extras["reasoning_effort"] = reasoning_effort
        else:
            extras["thinking"] = {"type": "disabled"}
    elif caps.thinking_param == "enable_thinking":
        extras["enable_thinking"] = bool(thinking_on)
    # generic: no non-standard parameter

    # DeepSeek thinking mode forbids sampling params.
    if thinking_on and caps.vendor in (VENDOR_DEEPSEEK, VENDOR_BAILIAN):
        for key in _SAMPLING_KEYS:
            extras.pop(key, None)
        return extras

    if temperature is not None:
        extras["temperature"] = temperature
    return extras
