"""Style adaptation orchestration."""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field, ValidationError

from app.llm.base import LLMOutputError
from app.llm.factory import get_provider_for_task
from app.prompts import render_prompt
from app.schemas import AdaptChange, AdaptResponse, Platform
from app.services.common import validate_content
from app.services.llm_runner import run_json_task

logger = logging.getLogger(__name__)


class ModelAdaptChange(BaseModel):
    type: str = ""
    reason: str = ""


class ModelAdaptOutput(BaseModel):
    platform: str = ""
    title: str = ""
    revisedText: str = Field(min_length=1)
    styleSummary: str = ""
    changes: list[ModelAdaptChange] = Field(default_factory=list)


async def run_adapt(content: str, platform: Platform, requirements: str) -> AdaptResponse:
    text = validate_content(content)
    provider = get_provider_for_task("adapt")
    user_prompt = render_prompt(
        "style_adapt",
        PLATFORM=platform.value,
        CONTENT=text,
        REQUIREMENTS=requirements.strip() or "无",
    )
    data = await run_json_task(provider, task="adapt", user_prompt=user_prompt)
    try:
        parsed = ModelAdaptOutput.model_validate(data)
    except ValidationError as exc:
        logger.warning(
            "模型风格适配输出未通过Schema校验: %s",
            [(e.get("loc"), e.get("type")) for e in exc.errors()[:3]],
        )
        raise LLMOutputError("模型风格适配结果未通过格式校验") from exc

    changes = [AdaptChange(type=item.type, reason=item.reason) for item in parsed.changes]
    logger.info("风格适配完成: platform=%s 内容长度=%d", platform.value, len(text))
    return AdaptResponse(
        platform=platform,
        title=parsed.title,
        revisedText=parsed.revisedText,
        styleSummary=parsed.styleSummary,
        changes=changes,
    )
