"""API routes. Raw model exceptions are never surfaced to the client."""
from __future__ import annotations

import logging

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.config import get_settings
from app.llm.base import LLMBusyError, LLMError, LLMOutputError
from app.schemas import (
    AdaptRequest,
    AdaptResponse,
    AuditRequest,
    AuditResponse,
    HealthResponse,
    PolishRequest,
    PolishResponse,
)
from app.services.adapt_service import run_adapt
from app.services.audit_jobs import job_store
from app.services.audit_service import run_audit
from app.services.file_extract import ExtractError, extract
from app.services.polish_service import run_polish

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def _translate_llm_error(exc: LLMError) -> HTTPException:
    if isinstance(exc, LLMBusyError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, LLMOutputError):
        return HTTPException(status_code=502, detail="模型输出格式异常，请重试或切换到Mock模式")
    return HTTPException(status_code=502, detail=str(exc))


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    mock = settings.use_mock_llm or settings.llm_provider == "mock"
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        provider="mock" if mock else "deepseek",
        model="" if mock else settings.deepseek_model,
        mock=mock,
    )


@router.post("/ai/audit", response_model=AuditResponse)
async def audit(request: AuditRequest) -> AuditResponse:
    logger.info("收到审稿请求: 内容长度=%d 附件数=%d", len(request.content), len(request.attachments))
    try:
        return await run_audit(request.content)
    except HTTPException:
        raise
    except LLMError as exc:
        raise _translate_llm_error(exc) from None


@router.post("/ai/polish", response_model=PolishResponse)
async def polish(request: PolishRequest) -> PolishResponse:
    logger.info("收到润色请求: 内容长度=%d level=%s", len(request.content), request.level.value)
    try:
        return await run_polish(request.content, request.level.value)
    except HTTPException:
        raise
    except LLMError as exc:
        raise _translate_llm_error(exc) from None


@router.post("/ai/adapt", response_model=AdaptResponse)
async def adapt(request: AdaptRequest) -> AdaptResponse:
    logger.info(
        "收到风格适配请求: 内容长度=%d platform=%s", len(request.content), request.platform.value
    )
    try:
        return await run_adapt(request.content, request.platform, request.requirements)
    except HTTPException:
        raise
    except LLMError as exc:
        raise _translate_llm_error(exc) from None


@router.post("/files/extract")
async def files_extract(file: UploadFile = File(...)) -> dict:  # noqa: B008
    data = await file.read()
    logger.info(
        "文档提取: 类型=%s 大小=%d", (file.filename or "").split(".")[-1], len(data)
    )
    try:
        return extract(file.filename or "upload", data)
    except ExtractError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


@router.post("/ai/audit/jobs")
async def create_audit_job(request: AuditRequest) -> dict:
    try:
        return job_store.create(request.content)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.post("/ai/audit/longform")
async def longform_audit(request: AuditRequest) -> dict:
    from app.llm.factory import get_provider_for_task
    from app.services.longform.audit import run_longform_audit

    try:
        response, meta = await run_longform_audit(
            request.content, get_provider_for_task("longform_audit")
        )
    except HTTPException:
        raise
    except LLMError as exc:
        raise _translate_llm_error(exc) from None
    return {"summary": response.summary, "issues": response.issues, "meta": meta}


@router.get("/ai/audit/jobs/{job_id}")
async def get_audit_job(job_id: str) -> dict:
    view = job_store.view(job_id)
    if view is None:
        raise HTTPException(status_code=404, detail="任务不存在或已过期（服务重启会丢失任务）。")
    return view


@router.delete("/ai/audit/jobs/{job_id}")
async def cancel_audit_job(job_id: str) -> dict:
    if not job_store.cancel(job_id):
        raise HTTPException(status_code=404, detail="任务不存在或已过期。")
    return {"jobId": job_id, "status": "cancelled"}
