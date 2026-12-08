"""Optional protected model-admin API. Disabled by default.

Requires X-Model-Admin-Token matched against MODEL_ADMIN_TOKEN using a
constant-time comparison. Never returns keys, full base URLs, internal prompts
or organization-sensitive rules. Not exposed to the normal editor frontend.
"""
from __future__ import annotations

import hmac
import os

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.config import get_settings
from app.services import model_router

admin_router = APIRouter(prefix="/api/admin")


def _authorized(token: str | None) -> bool:
    expected = get_settings().model_admin_token or os.environ.get(
        "MODEL_ADMIN_TOKEN", ""
    )
    if not expected or not token:
        return False
    return hmac.compare_digest(token.encode(), expected.encode())


def _check(token: str | None) -> None:
    if not _authorized(token):
        raise HTTPException(status_code=403, detail="无权限访问模型管理接口")


def _mask_base_url(url: str) -> str:
    if not url:
        return ""
    return url[:12] + "…" if len(url) > 12 else "…"


class RouteUpdate(BaseModel):
    profile: str


@admin_router.get("/models")
async def list_models(x_model_admin_token: str | None = Header(default=None)) -> dict:
    _check(x_model_admin_token)
    registry = model_router.load_registry().get("profiles", {})
    models = []
    for profile_id, profile in registry.items():
        base_url = os.environ.get(profile.get("base_url_env", ""), "")
        models.append(
            {
                "profileId": profile_id,
                "displayName": profile.get("display_name", ""),
                "model": profile.get("model", ""),
                "vendor": profile.get("vendor", ""),
                "thinking": profile.get("thinking", "auto"),
                "baseUrl": _mask_base_url(base_url),
                "keyConfigured": bool(os.environ.get(profile.get("api_key_env", ""))),
            }
        )
    return {"models": models}


@admin_router.get("/model-routes")
async def get_routes(x_model_admin_token: str | None = Header(default=None)) -> dict:
    _check(x_model_admin_token)
    return {"routes": model_router.route_snapshot()}


@admin_router.put("/model-routes/{task}")
async def set_route(
    task: str,
    update: RouteUpdate,
    x_model_admin_token: str | None = Header(default=None),
) -> dict:
    _check(x_model_admin_token)
    ok, message = model_router.set_route(task, update.profile)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"task": task, "change": message}


@admin_router.get("/models/profiles")
async def list_profiles(x_model_admin_token: str | None = Header(default=None)) -> dict:
    _check(x_model_admin_token)
    profiles = []
    for profile_id, profile in model_router.load_registry().get("profiles", {}).items():
        profiles.append(
            {
                "id": profile_id,
                "displayName": profile.get("displayName", ""),
                "vendor": profile.get("vendor", ""),
                "enabled": profile.get("enabled", True),
                "model": os.environ.get(
                    profile.get("modelEnv") or profile.get("model_env", ""), ""
                ),
            }
        )
    return {"profiles": profiles}


@admin_router.get("/models/routes")
async def get_models_routes(x_model_admin_token: str | None = Header(default=None)) -> dict:
    _check(x_model_admin_token)
    return {"routes": model_router.route_snapshot()}


@admin_router.get("/models/history")
async def get_history(x_model_admin_token: str | None = Header(default=None)) -> dict:
    _check(x_model_admin_token)
    return {"history": model_router.history()}


@admin_router.post("/models/profiles/{profile_id}/test")
async def test_profile(
    profile_id: str, x_model_admin_token: str | None = Header(default=None)
) -> dict:
    _check(x_model_admin_token)
    ok, reason = model_router.validate_profile(profile_id)
    if not ok:
        return {"ok": False, "reason": reason}
    return {"ok": True, "reason": "结构校验通过（认证预检需通过 CLI 执行）"}


class SwitchRequest(BaseModel):
    task: str
    profile: str


@admin_router.post("/models/routes/switch")
async def switch_route(
    update: SwitchRequest, x_model_admin_token: str | None = Header(default=None)
) -> dict:
    _check(x_model_admin_token)
    ok, message = model_router.set_route(update.task, update.profile)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"change": message}


class SwitchAllRequest(BaseModel):
    provider: str


@admin_router.post("/models/routes/switch-all")
async def switch_all(
    update: SwitchAllRequest, x_model_admin_token: str | None = Header(default=None)
) -> dict:
    _check(x_model_admin_token)
    ok, message = model_router.switch_all(update.provider)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"change": message}


@admin_router.post("/models/routes/rollback")
async def rollback_routes(x_model_admin_token: str | None = Header(default=None)) -> dict:
    _check(x_model_admin_token)
    ok, message = model_router.rollback()
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"change": message}


# ---- Prompt management (separate gate: PROMPT_ADMIN_ENABLED) ----
from pathlib import Path as _Path

from app.prompts.manager import (
    PromptManager as _PromptManager,
)
from app.prompts.manager import (
    PromptRepository as _PromptRepository,
)
from app.prompts.manager import (
    validate_template as _validate_template,
)

prompt_admin_router = APIRouter(prefix="/api/admin/prompts")
_LEGACY_DIR = _Path(__file__).resolve().parents[2] / "app" / "prompts"


def _prompt_manager() -> _PromptManager:
    manager = _PromptManager(_PromptRepository())
    manager.migrate_from_legacy(_LEGACY_DIR)
    return manager


def _prompt_authorized(token: str | None) -> bool:
    expected = get_settings().prompt_admin_token or os.environ.get(
        "PROMPT_ADMIN_TOKEN", ""
    )
    if not expected or not token:
        return False
    return hmac.compare_digest(token.encode(), expected.encode())


def _pcheck(token: str | None) -> None:
    if not _prompt_authorized(token):
        raise HTTPException(status_code=403, detail="无权限访问提示词管理接口")


@prompt_admin_router.get("")
async def list_prompts(x_prompt_admin_token: str | None = Header(default=None)) -> dict:
    _pcheck(x_prompt_admin_token)
    manager = _prompt_manager()
    return {
        "prompts": [
            {"id": pid, "active": manager.repo.get(pid).version}
            for pid in manager.repo.list_ids()
            if manager.repo.get(pid)
        ]
    }


@prompt_admin_router.get("/{prompt_id}")
async def get_prompt(
    prompt_id: str, x_prompt_admin_token: str | None = Header(default=None)
) -> dict:
    _pcheck(x_prompt_admin_token)
    record = _prompt_manager().repo.get(prompt_id)
    if not record:
        raise HTTPException(status_code=404, detail="提示词不存在")
    return {
        "id": record.prompt_id,
        "type": record.prompt_type,
        "version": record.version,
        "checksum": record.checksum,
        "variables": record.variables,
        "content": record.content,
    }


@prompt_admin_router.post("/{prompt_id}/validate")
async def validate_prompt(
    prompt_id: str, x_prompt_admin_token: str | None = Header(default=None)
) -> dict:
    _pcheck(x_prompt_admin_token)
    record = _prompt_manager().repo.get(prompt_id)
    if not record:
        raise HTTPException(status_code=404, detail="提示词不存在")
    ok, errors = _validate_template(record.content)
    return {"valid": ok, "errors": errors}


@prompt_admin_router.post("/{prompt_id}/publish")
async def publish_prompt(
    prompt_id: str,
    update: RouteUpdate,
    x_prompt_admin_token: str | None = Header(default=None),
) -> dict:
    _pcheck(x_prompt_admin_token)
    manager = _prompt_manager()
    record = manager.repo.get(prompt_id, update.profile)
    if not record:
        raise HTTPException(status_code=404, detail="版本不存在")
    ok, errors = _validate_template(record.content)
    if not ok:
        raise HTTPException(status_code=400, detail="; ".join(errors))
    if not manager.repo.publish(prompt_id, update.profile):
        raise HTTPException(status_code=400, detail="发布失败")
    return {"id": prompt_id, "active": update.profile}


@prompt_admin_router.post("/{prompt_id}/rollback")
async def rollback_prompt(
    prompt_id: str,
    update: RouteUpdate,
    x_prompt_admin_token: str | None = Header(default=None),
) -> dict:
    _pcheck(x_prompt_admin_token)
    if not _prompt_manager().repo.publish(prompt_id, update.profile):
        raise HTTPException(status_code=400, detail="回滚失败")
    return {"id": prompt_id, "active": update.profile}
