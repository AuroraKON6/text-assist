"""Prompt loading. Prompts live in this directory and are never exposed to the browser."""
from __future__ import annotations

from pathlib import Path

PROMPT_VERSION = "demo-v2.2"

_PROMPT_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    path = _PROMPT_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8")


def render_prompt(name: str, **variables: str) -> str:
    text = load_prompt(name)
    for key, value in variables.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def base_system_prompt() -> str:
    return load_prompt("base_system")
