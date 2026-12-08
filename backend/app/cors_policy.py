"""CORS origin policy with production safety checks."""
from __future__ import annotations

_DEFAULT_DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class CorsConfigError(Exception):
    """Raised when CORS configuration is unsafe for the target environment."""


def parse_cors_origins(app_env: str, raw: str) -> list[str]:
    """Parse CORS_ALLOWED_ORIGINS (comma separated).

    - development: empty value falls back to local dev origins.
    - production: origins must be explicitly configured; wildcard is forbidden.
    """
    origins = [origin.strip() for origin in (raw or "").split(",") if origin.strip()]
    env = (app_env or "development").strip().lower()
    if env == "production":
        if not origins:
            raise CorsConfigError(
                "生产环境必须配置 CORS_ALLOWED_ORIGINS（填写大项目真实前端域名）"
            )
        if "*" in origins:
            raise CorsConfigError("生产环境禁止使用通配符 CORS")
        return origins
    return origins or list(_DEFAULT_DEV_ORIGINS)
