"""PromptComposer: the single place that assembles layered prompts.

Composition order (high -> low priority), with the untrusted article always
appended last by the caller so it can never override upper layers:

  enterprise_system + tv_media_policy + factual_integrity + privacy_copyright
  + broadcast_style + <task>  (+ model adapter appended at request time)

Business services must NOT concatenate prompt layers themselves.
"""
from __future__ import annotations

from pathlib import Path

from app.config import get_settings

_PROMPT_DIR = Path(__file__).resolve().parent
_LEGACY_PROFILE = "legacy"

_LAYER_ORDER = [
    "enterprise_system.md",
    "tv_media_policy.md",
    "factual_integrity.md",
    "privacy_copyright.md",
    "broadcast_style.md",
]

_TASK_FILES = {"audit": "audit.md", "polish": "polish.md", "adapt": "style_adapt.md"}


def active_profile() -> str:
    return get_settings().prompt_profile or _LEGACY_PROFILE


def prompt_version() -> str:
    profile = active_profile()
    if profile == "tv_enterprise_v1":
        return "tv-enterprise-v1.0"
    from app.prompts import PROMPT_VERSION

    return PROMPT_VERSION


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def compose_system(task: str) -> str:
    """Return the composed system prompt for the active profile."""
    profile = active_profile()
    if profile == _LEGACY_PROFILE:
        from app.prompts import base_system_prompt

        return base_system_prompt()

    profile_dir = _PROMPT_DIR / "profiles" / profile
    layers = [_read(profile_dir / name) for name in _LAYER_ORDER]
    task_file = _TASK_FILES.get(task, "audit.md")
    layers.append(_read(profile_dir / task_file))
    return "\n\n".join(layer.strip() for layer in layers)


def model_adapter_prompt(adapter: str) -> str:
    path = _PROMPT_DIR / "model_adapters" / f"{adapter}.md"
    if not path.exists():
        path = _PROMPT_DIR / "model_adapters" / "generic_openai.md"
    return _read(path)
