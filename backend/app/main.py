"""FastAPI application entrypoint."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import router
from app.config import get_settings
from app.cors_policy import CorsConfigError, parse_cors_origins
from app.request_id import RequestIdMiddleware, configure_logging

logger = logging.getLogger(__name__)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    try:
        origins = parse_cors_origins(settings.app_env, settings.cors_allowed_origins)
    except CorsConfigError as exc:
        # 启动期安全错误：明确失败，而不是带着危险配置运行
        raise RuntimeError(f"CORS 配置不安全：{exc}") from exc

    app = FastAPI(title="文本智能辅助工具 API", version=settings.app_version)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,  # 绝不允许 credentials 与宽松来源组合
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.include_router(router)

    if settings.model_admin_enabled:
        from app.api.admin import admin_router

        app.include_router(admin_router)

    if settings.prompt_admin_enabled:
        from app.api.admin import prompt_admin_router

        app.include_router(prompt_admin_router)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "requestId": _request_id(request)},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"detail": exc.errors(), "requestId": _request_id(request)},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        # 堆栈只进服务端日志，不进响应
        logger.exception("未处理异常 type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "服务器内部错误，请稍后重试", "requestId": _request_id(request)},
        )

    return app


app = create_app()
