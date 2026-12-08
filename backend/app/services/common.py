"""Shared request validation helpers."""
from __future__ import annotations

from fastapi import HTTPException

from app.config import get_settings


def validate_content(content: str) -> str:
    """Validate and return the ORIGINAL text (unmodified).

    Positions are computed against the exact string the client holds, so we
    must not strip or rewrite it here.
    """
    if content is None or not content.strip():
        raise HTTPException(status_code=400, detail="稿件内容不能为空")
    limit = get_settings().max_content_chars
    if len(content) > limit:
        raise HTTPException(
            status_code=400,
            detail=f"稿件过长（{len(content)}字），超过单次处理上限{limit}字，请分段提交",
        )
    return content
