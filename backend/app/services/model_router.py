"""ModelRouter: ProviderRegistry + TaskRoutes with credential isolation.

Two-layer design (inspired by CC Switch, independently implemented):
- ProviderRegistry (config/model_registry.yaml): available vendor/model Profiles.
- TaskRoutes (runtime/model_routes.json): per-task current Profile.

Credential isolation: each Profile binds a vendor to a specific base-url env and
api-key env. A DeepSeek Profile must use DEEPSEEK_* and a DeepSeek domain; a
Bailian Profile must use BAILIAN_* and an Aliyun domain. Cross-binding is
rejected. Keys are never stored, logged or returned.

Switch flow: validate structure -> check env present -> validate credential
binding -> (caller runs auth preflight) -> snapshot old routes -> atomic write
-> audit log. History keeps the last 20 versions; rollback creates a new
routeVersion rather than deleting history.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import yaml

from app.config import get_settings

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_REGISTRY_PATH = _BACKEND_ROOT / "config" / "model_registry.yaml"
_ROUTES_PATH = _BACKEND_ROOT / "runtime" / "model_routes.json"
_HISTORY_PATH = _BACKEND_ROOT / "runtime" / "model_routes_history.json"
_MAX_HISTORY = 20

_lock = threading.Lock()
_last_valid_routes: dict | None = None

VENDOR_EXPECTED = {
    "deepseek": {
        "apiKeyEnv": "DEEPSEEK_API_KEY",
        "baseUrlEnv": "DEEPSEEK_BASE_URL",
        "domains": ("api.deepseek.com",),
    },
    "aliyun_model_studio": {
        "apiKeyEnv": "BAILIAN_API_KEY",
        "baseUrlEnv": "BAILIAN_BASE_URL",
        "domains": ("aliyuncs.com",),
    },
}


def _settings_env_map() -> dict:
    s = get_settings()
    return {
        "DEEPSEEK_BASE_URL": s.deepseek_base_url,
        "DEEPSEEK_API_KEY": s.deepseek_api_key,
        "DEEPSEEK_MODEL": s.deepseek_model,
        "BAILIAN_BASE_URL": s.bailian_base_url,
        "BAILIAN_API_KEY": s.bailian_api_key,
        "BAILIAN_MODEL": s.bailian_model,
    }


def env_value(name: str) -> str:
    """Resolve an env var from the process env first, then from .env (settings)."""
    return os.environ.get(name) or _settings_env_map().get(name, "")


def _key_env(profile: dict) -> str:
    return profile.get("apiKeyEnv") or profile.get("api_key_env") or ""


def _base_env(profile: dict) -> str:
    return profile.get("baseUrlEnv") or profile.get("base_url_env") or ""


def load_registry() -> dict:
    with _REGISTRY_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def get_profile(profile_id: str) -> dict | None:
    return load_registry().get("profiles", {}).get(profile_id)


def validate_credential_binding(profile: dict) -> tuple[bool, str]:
    vendor = profile.get("vendor", "")
    expected = VENDOR_EXPECTED.get(vendor)
    if expected is None:
        return False, f"未知供应商: {vendor}"
    if _key_env(profile) != expected["apiKeyEnv"]:
        return False, f"供应商 {vendor} 的 Key 变量必须为 {expected['apiKeyEnv']}"
    if _base_env(profile) != expected["baseUrlEnv"]:
        return False, f"供应商 {vendor} 的 BaseURL 变量必须为 {expected['baseUrlEnv']}"
    base_url = env_value(expected["baseUrlEnv"])
    if base_url and not any(d in base_url.lower() for d in expected["domains"]):
        return False, f"供应商 {vendor} 的 BaseURL 域名不匹配"
    return True, "ok"


def validate_profile(profile_id: str) -> tuple[bool, str]:
    profile = get_profile(profile_id)
    if profile is None:
        return False, f"Profile 不存在: {profile_id}"
    if not profile.get("enabled", True):
        return False, f"Profile 未启用: {profile_id}"
    ok, reason = validate_credential_binding(profile)
    if not ok:
        return False, reason
    if not env_value(_key_env(profile)):
        return False, f"缺少 API Key 环境变量 {_key_env(profile)}，不能启用该 Profile"
    return True, "ok"


def _load_routes_unlocked() -> dict:
    global _last_valid_routes
    try:
        with _ROUTES_PATH.open(encoding="utf-8") as fh:
            routes = json.load(fh)
        _last_valid_routes = routes
        return routes
    except (OSError, json.JSONDecodeError):
        if _last_valid_routes is not None:
            return _last_valid_routes
        return {}


def load_routes() -> dict:
    with _lock:
        return _load_routes_unlocked()


def route_snapshot() -> dict:
    return dict(load_routes())


def profile_for_task(task: str, snapshot: dict | None = None) -> str | None:
    snapshot = snapshot if snapshot is not None else route_snapshot()
    return snapshot.get(task)


def snapshot_for_task(task: str) -> dict:
    """Immutable per-request snapshot (same for all chunks of one document)."""
    routes = route_snapshot()
    profile_id = routes.get(task)
    profile = get_profile(profile_id) if profile_id else None
    return {
        "task": task,
        "profileId": profile_id,
        "vendor": (profile or {}).get("vendor", ""),
        "protocol": (profile or {}).get("protocol", "openai"),
        "model": env_value(_model_env(profile or {})),
        "thinkingMode": (profile or {}).get("thinking", "auto"),
        "routeVersion": current_route_version(),
        "profileChecksum": _checksum(profile or {}),
        "createdAt": time.time(),
    }


def _model_env(profile: dict) -> str:
    return profile.get("modelEnv") or profile.get("model_env") or ""


def _checksum(obj: dict) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]


def _read_history() -> list:
    try:
        return json.loads(_HISTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _write_history(history: list) -> None:
    _HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    _HISTORY_PATH.write_text(
        json.dumps(history[-_MAX_HISTORY:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def current_route_version() -> int:
    history = _read_history()
    return history[-1]["routeVersion"] if history else 0


def _record_history(routes: dict, reason: str, previous: int) -> int:
    history = _read_history()
    version = (history[-1]["routeVersion"] if history else 0) + 1
    history.append(
        {
            "routeVersion": version,
            "createdAt": time.time(),
            "createdBy": "admin",
            "reason": reason,
            "routes": routes,
            "previousVersion": previous,
            "checksum": _checksum(routes),
        }
    )
    _write_history(history)
    return version


def _atomic_write(routes: dict) -> None:
    _ROUTES_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=_ROUTES_PATH.parent, prefix=".routes.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(routes, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, _ROUTES_PATH)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _audit_log(message: str) -> None:
    path = _BACKEND_ROOT / "runtime" / "modelctl_audit.log"
    try:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(message + "\n")
    except OSError:
        pass


_ALL_TASKS = [
    "audit", "polish", "adapt", "repair", "context_extract", "context_compact",
    "style_profile", "fact_extract", "entity_resolve", "section_summary",
    "global_consistency", "boundary_smoothing", "fact_verification",
    "style_drift_check", "longform_audit", "longform_polish", "longform_adapt",
]


def _vendor_route_map(vendor: str) -> dict:
    if vendor == "deepseek":
        audit_p, fast_p, repair_p = (
            "deepseek_v4_flash_audit", "deepseek_v4_flash_fast",
            "deepseek_v4_flash_repair",
        )
    else:
        audit_p, fast_p, repair_p = "bailian_text", "bailian_fast", "bailian_fast"
    routes = {}
    for task in _ALL_TASKS:
        if task in ("audit", "global_consistency", "longform_audit"):
            routes[task] = audit_p
        elif task == "repair":
            routes[task] = repair_p
        else:
            routes[task] = fast_p
    return routes


def set_route(task: str, profile_id: str) -> tuple[bool, str]:
    ok, reason = validate_profile(profile_id)
    if not ok:
        return False, reason
    with _lock:
        routes = _load_routes_unlocked()
        before = routes.get(task)
        previous = current_route_version()
        routes[task] = profile_id
        _atomic_write(routes)
        _record_history(routes, f"switch {task}", previous)
    _audit_log(f"route task={task} before={before} after={profile_id}")
    return True, f"{before} -> {profile_id}"


def switch_all(vendor: str) -> tuple[bool, str]:
    """Atomically switch ALL tasks to a vendor, or leave everything unchanged."""
    route_map = _vendor_route_map(vendor)
    for profile_id in set(route_map.values()):
        ok, reason = validate_profile(profile_id)
        if not ok:
            return False, reason
    with _lock:
        previous = current_route_version()
        _atomic_write(route_map)
        _record_history(route_map, f"switch-all {vendor}", previous)
    _audit_log(f"switch-all vendor={vendor}")
    return True, f"switch-all -> {vendor}"


def rollback() -> tuple[bool, str]:
    history = _read_history()
    if len(history) < 2:
        return False, "没有可回滚的历史版本"
    previous_entry = history[-2]
    with _lock:
        current = current_route_version()
        _atomic_write(previous_entry["routes"])
        _record_history(previous_entry["routes"], "rollback", current)
    _audit_log(f"rollback to routeVersion={previous_entry['routeVersion']}")
    return True, f"rollback -> {previous_entry['routeVersion']}"


def history() -> list:
    return _read_history()
