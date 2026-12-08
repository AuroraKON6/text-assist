"""Parse and repair JSON output from LLMs."""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.base import LLMOutputError

logger = logging.getLogger(__name__)

RepairFn = Callable[[str], Awaitable[str]]


def strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def extract_json(text: str) -> Any:
    """Parse JSON from model output; tolerates code fences and surrounding prose."""
    candidate = strip_code_fence(text)
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            return json.loads(candidate[start : end + 1])
        raise


async def parse_llm_json(raw: str, repair_fn: RepairFn) -> Any:
    """Parse model output as JSON; on failure ask the model once to repair it."""
    try:
        return extract_json(raw)
    except (json.JSONDecodeError, ValueError):
        logger.warning("模型输出不是合法JSON，尝试一次格式修复")
        repaired = await repair_fn(raw)
        try:
            return extract_json(repaired)
        except (json.JSONDecodeError, ValueError) as exc:
            raise LLMOutputError("模型输出格式异常，无法解析为JSON") from exc
