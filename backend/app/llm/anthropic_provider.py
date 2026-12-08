"""Anthropic Messages API compatible provider.

Used for gateways exposing the Anthropic protocol (e.g. ``.../apps/anthropic``).
The Messages API has no ``response_format`` parameter; JSON output relies on
prompt instructions plus backend parsing/schema validation. Timeout, retry
(max one) and logging rules match the OpenAI-compatible provider.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.llm.base import LLMError, LLMProvider

logger = logging.getLogger(__name__)

_ANTHROPIC_VERSION = "2023-06-01"
_DEFAULT_MAX_TOKENS = 8192
_RETRYABLE_NETWORK_ERRORS = (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout)
_NO_RETRY_TIMEOUT_ERRORS = (httpx.ReadTimeout, httpx.WriteTimeout)


def _timeout_phase(exc: httpx.HTTPError) -> str:
    if isinstance(exc, httpx.ConnectTimeout):
        return "connect"
    if isinstance(exc, httpx.ReadTimeout):
        return "read"
    if isinstance(exc, httpx.WriteTimeout):
        return "write"
    if isinstance(exc, httpx.PoolTimeout):
        return "pool"
    return "connect" if isinstance(exc, httpx.ConnectError) else "unknown"


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60.0,
        max_tokens: int = _DEFAULT_MAX_TOKENS,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._max_tokens = max_tokens
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)
        self.usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        self.usage_available = False

    def _record_usage(self, data: dict) -> str:
        usage = data.get("usage")
        if not isinstance(usage, dict):
            return ""
        try:
            input_tokens = int(usage.get("input_tokens") or 0)
            output_tokens = int(usage.get("output_tokens") or 0)
        except (TypeError, ValueError):
            return ""
        if not (input_tokens or output_tokens):
            return ""
        total_tokens = input_tokens + output_tokens
        self.usage_available = True
        self.usage["input_tokens"] += input_tokens
        self.usage["output_tokens"] += output_tokens
        self.usage["total_tokens"] += total_tokens
        return (
            f" inputTokens={input_tokens}"
            f" outputTokens={output_tokens}"
            f" totalTokens={total_tokens}"
        )

    async def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        enable_thinking: bool | None = None,
    ) -> str:
        # Anthropic Messages API 没有 enable_thinking 参数：接受但安全忽略，
        # 绝不把供应商专用参数发送到上游。
        del enable_thinking
        url = f"{self._base_url}/v1/messages"
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "temperature": 0.2,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }

        last_error = ""
        for attempt in (1, 2):  # 硬上限：单次业务调用最多2次HTTP请求
            started = time.perf_counter()
            try:
                response = await self._client.post(url, json=payload, headers=headers)
            except _NO_RETRY_TIMEOUT_ERRORS as exc:
                logger.warning(
                    "LLM请求超时（不重试） provider=%s model=%s timeoutPhase=%s attempt=%d",
                    self.name,
                    self._model,
                    _timeout_phase(exc),
                    attempt,
                )
                raise LLMError("模型服务响应超时，请稍后重试") from None
            except _RETRYABLE_NETWORK_ERRORS as exc:
                last_error = type(exc).__name__
                logger.warning(
                    "LLM请求网络异常 provider=%s model=%s timeoutPhase=%s attempt=%d type=%s",
                    self.name,
                    self._model,
                    _timeout_phase(exc),
                    attempt,
                    type(exc).__name__,
                )
                continue
            except httpx.HTTPError as exc:
                logger.warning(
                    "LLM请求传输异常（不重试） provider=%s model=%s timeoutPhase=%s type=%s",
                    self.name,
                    self._model,
                    _timeout_phase(exc),
                    type(exc).__name__,
                )
                raise LLMError("模型服务网络异常，请稍后重试") from None

            elapsed = time.perf_counter() - started
            if response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                logger.warning(
                    "LLM服务端错误 provider=%s model=%s status=%d elapsed=%.2fs attempt=%d",
                    self.name,
                    self._model,
                    response.status_code,
                    elapsed,
                    attempt,
                )
                continue

            if response.status_code >= 400:
                logger.error(
                    "LLM请求被拒绝 provider=%s model=%s status=%d",
                    self.name,
                    self._model,
                    response.status_code,
                )
                raise LLMError("模型服务拒绝了请求，请检查模型配置")

            try:
                data = response.json()
                content = "".join(
                    block.get("text", "")
                    for block in data["content"]
                    if isinstance(block, dict) and block.get("type") == "text"
                )
                if not content:
                    raise KeyError("empty text content")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMError("模型服务返回了无法识别的响应结构") from exc

            usage_info = self._record_usage(data)
            logger.info(
                "LLM调用完成 provider=%s model=%s status=ok elapsed=%.2fs attempt=%d%s",
                self.name,
                self._model,
                elapsed,
                attempt,
                usage_info,
            )
            return content

        raise LLMError(f"模型服务暂时不可用（{last_error}），已重试一次仍失败")

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
