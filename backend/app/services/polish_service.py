"""Polish orchestration."""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field, ValidationError

from app.llm.base import LLMOutputError
from app.llm.factory import get_provider_for_task
from app.prompts import render_prompt
from app.schemas import PolishChange, PolishResponse
from app.services.common import validate_content
from app.services.llm_runner import run_json_task

logger = logging.getLogger(__name__)


class ModelPolishChange(BaseModel):
    exactQuote: str = ""
    replacement: str = ""
    type: str = ""
    reason: str = ""


class ModelPolishOutput(BaseModel):
    revisedText: str = Field(min_length=1)
    summary: str = ""
    changes: list[ModelPolishChange] = Field(default_factory=list)


async def run_polish(content: str, level: str) -> PolishResponse:
    text = validate_content(content)
    provider = get_provider_for_task("polish")
    user_prompt = render_prompt("polish", LEVEL=level, CONTENT=text)
    data = await run_json_task(provider, task="polish", user_prompt=user_prompt)
    try:
        parsed = ModelPolishOutput.model_validate(data)
    except ValidationError as exc:
        logger.warning(
            "模型润色输出未通过Schema校验: %s",
            [(e.get("loc"), e.get("type")) for e in exc.errors()[:3]],
        )
        raise LLMOutputError("模型润色结果未通过格式校验") from exc

    changes = [
        PolishChange(
            exactQuote=item.exactQuote,
            replacement=item.replacement,
            type=item.type,
            reason=item.reason,
        )
        for item in parsed.changes
    ]
    logger.info("润色完成: level=%s 内容长度=%d", level, len(text))
    return PolishResponse(revisedText=parsed.revisedText, summary=parsed.summary, changes=changes)
