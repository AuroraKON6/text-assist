"""OpenAI-compatible chat completions provider.

JSON mode policy (LLM_JSON_MODE):
- strict: always send response_format={"type": "json_object"}.
- off:    never send response_format; rely on prompt-only JSON instructions.
- auto:   send response_format first; if the vendor explicitly rejects it as
          an unsupported parameter (400 mentioning response_format), retry
          once without it and remember the downgrade for later calls.
          Auth failures, insufficient balance and generic 400s are NOT
          treated as response_format incompatibility and are not retried.

Retry policy (hard cap: 2 HTTP requests per business call):
- Retryable once: ConnectTimeout / ConnectError / PoolTimeout, HTTP 5xx,
  and the one-shot response_format downgrade.
- Never retried: ReadTimeout / WriteTimeout (the request may already be
  processed or billed upstream), any other transport error, and all 4xx.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.llm.base import LLMError, LLMProvider

logger = logging.getLogger(__name__)

_JSON_MODE_POLICIES = ("auto", "strict", "off")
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


class OpenAICompatibleProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60.0,
        json_mode_policy: str = "auto",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._json_mode_policy = (
            json_mode_policy if json_mode_policy in _JSON_MODE_POLICIES else "auto"
        )
        self._response_format_supported = self._json_mode_policy != "off"
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)
        self.usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        self.usage_available = False

    def _send_response_format(self, json_mode: bool) -> bool:
        if not json_mode:
            return False
        if self._json_mode_policy == "strict":
            return True
        if self._json_mode_policy == "off":
            return False
        return self._response_format_supported  # auto

    @staticmethod
    def _is_response_format_error(response: httpx.Response) -> bool:
        """Only explicit 'response_format not supported' errors qualify."""
        try:
            data = response.json()
        except ValueError:
            return False
        error = data.get("error")
        if isinstance(error, dict):
            message = str(error.get("message", ""))
        elif isinstance(error, str):
            message = error
        else:
            message = str(data.get("message", ""))
        lowered = message.lower()
        return "response_format" in lowered or "response format" in lowered

    def _record_usage(self, data: dict) -> str:
        usage = data.get("usage")
        if not isinstance(usage, dict):
            return ""
        try:
            input_tokens = int(usage.get("prompt_tokens") or 0)
            output_tokens = int(usage.get("completion_tokens") or 0)
            total_tokens = int(usage.get("total_tokens") or 0) or (
                input_tokens + output_tokens
            )
        except (TypeError, ValueError):
            return ""
        if not (input_tokens or output_tokens or total_tokens):
            return ""
        self.usage_available = True
        self.usage["input_tokens"] += input_tokens
        self.usage["output_tokens"] += output_tokens
        self.usage["total_tokens"] += total_tokens
        return (
            f" inputTokens={input_tokens}"
            f" outputTokens={output_tokens}"
            f" totalTokens={total_tokens}"
        )

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def preflight(self) -> None:
        """Auth preflight via GET /models. 401/403 -> LLMAuthError, no retry."""
        from app.llm.base import LLMAuthError

        try:
            response = await self._client.get(
                f"{self._base_url}/models", headers=self._headers()
            )
        except httpx.HTTPError as exc:
            raise LLMError("预检网络异常") from exc
        if response.status_code in (401, 403):
            raise LLMAuthError("认证失败，请检查 API Key")
        if response.status_code >= 400:
            raise LLMError("预检失败")

    async def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        enable_thinking: bool | None = None,
    ) -> str:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        send_response_format = self._send_response_format(json_mode)
        degraded = False
        last_error = ""
        for attempt in (1, 2):  # 硬上限：单次业务调用最多2次HTTP请求
            payload: dict = {
                "model": self._model,
                "temperature": 0.2,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
            if send_response_format:
                payload["response_format"] = {"type": "json_object"}
            if enable_thinking is not None:
                payload["enable_thinking"] = bool(enable_thinking)

            started = time.perf_counter()
            try:
                response = await self._client.post(url, json=payload, headers=headers)
            except _NO_RETRY_TIMEOUT_ERRORS as exc:
                # ReadTimeout/WriteTimeout：上游可能已接收并计费，禁止自动重试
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
                # 其他传输错误（可能已收到部分响应）：保守处理，不重试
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

            if (
                response.status_code == 400
                and send_response_format
                and not degraded
                and self._json_mode_policy == "auto"
                and self._is_response_format_error(response)
            ):
                self._response_format_supported = False
                send_response_format = False
                degraded = True
                last_error = "HTTP 400"
                logger.warning(
                    "供应商不支持response_format，降级为提示词约束JSON并重试一次"
                    " provider=%s model=%s status=400",
                    self.name,
                    self._model,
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
                content = data["choices"][0]["message"]["content"]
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
