"""Shared LLM task runner: single call path for audit/polish/adapt.

Consolidates system prompt injection, JSON mode, per-task thinking mode,
in-process concurrency protection, parse + one repair retry, and structured
logging (provider, task, prompt version, thinking, queue wait, elapsed).
API keys, full article text, prompts and reasoning content are never logged.

Concurrency: one semaphore guards the whole task (main call + optional
repair), so repair never re-acquires the semaphore and cannot deadlock.
Queue timeout raises LLMBusyError (mapped to HTTP 503) without calling the
model and without counting against network retries. This is a per-process
limit: with multiple workers the total concurrency is workers × limit.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from app.config import get_settings
from app.llm.base import LLMBusyError, LLMError, LLMProvider
from app.llm.json_utils import parse_llm_json
from app.prompts import PROMPT_VERSION, base_system_prompt

logger = logging.getLogger(__name__)

_TASK_SETTING_KEYS = {
    "audit": "llm_audit_thinking",
    "polish": "llm_polish_thinking",
    "adapt": "llm_adapt_thinking",
}

# 评测进程内的临时覆盖（--thinking-mode），不影响 .env
_thinking_override: str | None = None

# 进程内并发保护（按事件循环缓存，避免跨循环复用）
_semaphore: asyncio.Semaphore | None = None
_semaphore_loop_id: int | None = None
_semaphore_limit: int | None = None


def set_thinking_override(mode: str | None) -> None:
    global _thinking_override
    _thinking_override = mode if mode in ("on", "off") else None


def reset_concurrency() -> None:
    global _semaphore, _semaphore_loop_id, _semaphore_limit
    _semaphore = None
    _semaphore_loop_id = None
    _semaphore_limit = None


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore, _semaphore_loop_id, _semaphore_limit
    settings = get_settings()
    limit = max(1, settings.llm_max_concurrency)
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = None
    if (
        _semaphore is None
        or _semaphore_loop_id != loop_id
        or _semaphore_limit != limit
    ):
        _semaphore = asyncio.Semaphore(limit)
        _semaphore_loop_id = loop_id
        _semaphore_limit = limit
    return _semaphore


def resolve_thinking(task: str) -> tuple[str, bool | None]:
    """Return (mode, enable_thinking param) for a task.

    Priority: eval override (on/off, non-repair tasks) > per-task env setting.
    auto -> None (do not send the parameter), on -> True, off -> False.
    """
    settings = get_settings()
    if task == "repair":
        raw = settings.llm_repair_thinking
    else:
        raw = getattr(settings, _TASK_SETTING_KEYS.get(task, "llm_audit_thinking"))
        if _thinking_override in ("on", "off"):
            raw = _thinking_override
    mode = raw if raw in ("on", "off") else "auto"
    if mode == "on":
        return mode, True
    if mode == "off":
        return mode, False
    return "auto", None


async def run_json_task(
    provider: LLMProvider, *, task: str, user_prompt: str
) -> Any:
    """Call the model once (plus one format-repair retry) and return parsed JSON.

    The whole task holds one concurrency slot; repair reuses the same slot.
    """
    settings = get_settings()
    semaphore = _get_semaphore()

    queue_started = time.perf_counter()
    try:
        await asyncio.wait_for(
            semaphore.acquire(), timeout=settings.llm_queue_timeout_seconds
        )
    except asyncio.TimeoutError:
        logger.warning(
            "模型排队超时（未调用模型） task=%s provider=%s status=queue_timeout "
            "queueWaitMs=%.0f limit=%d",
            task,
            provider.name,
            (time.perf_counter() - queue_started) * 1000,
            max(1, settings.llm_max_concurrency),
        )
        raise LLMBusyError("当前使用人数较多，请稍后重试。") from None
    queue_wait_ms = (time.perf_counter() - queue_started) * 1000

    mode, enable_thinking = resolve_thinking(task)
    started = time.perf_counter()
    try:
        raw = await provider.complete(
            system=base_system_prompt(),
            user=user_prompt,
            json_mode=True,
            enable_thinking=enable_thinking,
        )

        async def repair(bad_output: str) -> str:
            repair_mode, repair_thinking = resolve_thinking("repair")
            logger.info(
                "尝试格式修复 task=%s provider=%s thinking=%s",
                task,
                provider.name,
                repair_mode,
            )
            return await provider.complete(
                system="你是一个JSON格式修复器，只输出合法JSON。",
                user=(
                    "下面的文本本应是一段合法JSON，但格式有误。"
                    "请只输出修复后的合法JSON，不要输出任何解释、前后缀或Markdown代码块。\n\n"
                    f"{bad_output[:4000]}"
                ),
                json_mode=True,
                enable_thinking=repair_thinking,
            )

        data = await parse_llm_json(raw, repair)
    except LLMError:
        logger.info(
            "模型调用失败 task=%s provider=%s promptVersion=%s thinking=%s "
            "queueWaitMs=%.0f modelElapsedMs=%.0f status=error",
            task,
            provider.name,
            PROMPT_VERSION,
            mode,
            queue_wait_ms,
            (time.perf_counter() - started) * 1000,
        )
        raise
    else:
        logger.info(
            "模型调用成功 task=%s provider=%s promptVersion=%s thinking=%s "
            "queueWaitMs=%.0f modelElapsedMs=%.0f status=ok",
            task,
            provider.name,
            PROMPT_VERSION,
            mode,
            queue_wait_ms,
            (time.perf_counter() - started) * 1000,
        )
        return data
    finally:
        semaphore.release()
