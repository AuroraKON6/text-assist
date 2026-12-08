"""DeepSeek official provider (api.deepseek.com, OpenAI protocol).

Thinking mode uses the official ``thinking`` object only — ``enable_thinking``
is never sent. ``reasoning_effort`` is sent only when thinking is enabled.
Auth preflight uses GET /models; a 401/403 raises LLMAuthError immediately and
is never retried. JSON mode keeps the auto/strict/off strategy with a single
safe degrade only on an explicit response_format 400.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.llm.base import LLMAuthError, LLMError, LLMOutputError, LLMProvider

logger = logging.getLogger(__name__)


class DeepSeekProvider(LLMProvider):
    name = "deepseek"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60.0,
        json_mode_policy: str = "auto",
        thinking_mode: str = "auto",
        reasoning_effort: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._json_mode_policy = json_mode_policy
        self._thinking_mode = thinking_mode
        self._reasoning_effort = reasoning_effort
        self._response_format_supported = json_mode_policy != "off"
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)
        self.usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        self.usage_available = False

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def preflight(self) -> None:
        """Auth preflight via GET /models. 401/403 -> LLMAuthError, no retry."""
        try:
            response = await self._client.get(
                f"{self._base_url}/models", headers=self._headers()
            )
        except httpx.HTTPError as exc:
            raise LLMError("DeepSeek 预检网络异常") from exc
        if response.status_code in (401, 403):
            raise LLMAuthError("DeepSeek 认证失败，请检查 DEEPSEEK_API_KEY")
        if response.status_code >= 400:
            raise LLMError("DeepSeek 预检失败")

    def _thinking_extras(self) -> dict:
        if self._thinking_mode == "on":
            extras = {"thinking": {"type": "enabled"}}
            if self._reasoning_effort in ("high", "max"):
                extras["reasoning_effort"] = self._reasoning_effort
            return extras
        if self._thinking_mode == "off":
            return {"thinking": {"type": "disabled"}}
        return {}  # auto: no thinking param

    async def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        enable_thinking: bool | None = None,
    ) -> str:
        url = f"{self._base_url}/chat/completions"
        send_rf = json_mode and self._response_format_supported
        for attempt in (1, 2):
            payload = {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                **self._thinking_extras(),
            }
            if send_rf:
                payload["response_format"] = {"type": "json_object"}
            started = time.perf_counter()
            try:
                response = await self._client.post(
                    url, json=payload, headers=self._headers()
                )
            except httpx.HTTPError as exc:
                logger.warning("DeepSeek 网络异常 attempt=%d type=%s", attempt, type(exc).__name__)
                if attempt == 1:
                    continue
                raise LLMError("DeepSeek 网络异常") from exc
            elapsed = time.perf_counter() - started
            if response.status_code in (401, 403):
                raise LLMAuthError("DeepSeek 认证失败，请检查 DEEPSEEK_API_KEY")
            if (
                response.status_code == 400
                and send_rf
                and self._json_mode_policy == "auto"
                and "response_format" in response.text
            ):
                send_rf = False  # single safe degrade
                if attempt == 1:
                    continue
            if response.status_code >= 400:
                raise LLMError(f"DeepSeek 请求被拒绝 status={response.status_code}")
            try:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMOutputError("DeepSeek 响应结构无法识别") from exc
            self._record_usage(data)
            logger.info(
                "DeepSeek 调用完成 model=%s thinking=%s status=ok elapsed=%.2fs",
                self._model,
                self._thinking_mode,
                elapsed,
            )
            return content
        raise LLMError("DeepSeek 请求失败")

    def _record_usage(self, data: dict) -> None:
        usage = data.get("usage")
        if not isinstance(usage, dict):
            return
        try:
            self.usage["input_tokens"] += int(usage.get("prompt_tokens") or 0)
            self.usage["output_tokens"] += int(usage.get("completion_tokens") or 0)
            self.usage["total_tokens"] += int(usage.get("total_tokens") or 0)
            self.usage_available = True
        except (TypeError, ValueError):
            return

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
