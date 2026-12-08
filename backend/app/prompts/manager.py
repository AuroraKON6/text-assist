"""PromptManager / PromptRepository: configurable, versioned, rollback-able.

Prompts are stored as files under ``backend/prompt_store/`` with a
``versions.json`` index; they are NOT Python string constants. Business code
obtains composed prompts only through :class:`PromptManager`. Templates use a
whitelist of variables; unknown/missing variables fail validation; no code
execution, no dynamic includes, no env access.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_STORE = _BACKEND_ROOT / "prompt_store"

PROMPT_TYPES = [
    "system_core",
    "enterprise_policy",
    "organization_policy",
    "task_prompt",
    "model_adapter",
    "output_contract",
]

WHITELIST_VARS = {
    "DOCUMENT_CONTEXT",
    "CHUNK_CONTENT",
    "PREVIOUS_TAIL",
    "NEXT_HEAD",
    "RULE_DESCRIPTION",
    "OUTPUT_SCHEMA",
    "PLATFORM",
    "POLISH_LEVEL",
    "CONTENT",
    "RULES",
    "LEVEL",
    "SCENE",
    "REQUIREMENTS",
}

_VAR_RE = re.compile(r"\{\{([A-Z_]+)\}\}")


def checksum_of(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def find_variables(content: str) -> list[str]:
    return sorted(set(_VAR_RE.findall(content)))


def validate_template(content: str, required_vars: list[str] | None = None) -> tuple[bool, list[str]]:
    errors = []
    used = find_variables(content)
    for var in used:
        if var not in WHITELIST_VARS:
            errors.append(f"未知模板变量: {var}")
    for var in required_vars or []:
        if var not in used:
            errors.append(f"缺少必填变量: {var}")
    return (not errors, errors)


def render_template(content: str, variables: dict) -> str:
    for key, value in variables.items():
        if key in WHITELIST_VARS:
            content = content.replace("{{" + key + "}}", str(value))
    return content


@dataclass
class PromptRecord:
    prompt_id: str
    prompt_type: str
    profile: str
    content: str
    variables: list
    version: str
    status: str
    checksum: str
    created_at: float = field(default_factory=time.time)
    created_by: str = "system"
    change_note: str = ""


class PromptRepository:
    def __init__(self, store: Path = _STORE):
        self.store = store
        self.store.mkdir(parents=True, exist_ok=True)
        self.index = self.store / "versions.json"

    def _load_index(self) -> dict:
        if not self.index.exists():
            return {}
        try:
            return json.loads(self.index.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_index(self, index: dict) -> None:
        tmp = self.index.with_suffix(".tmp")
        tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.index)  # atomic

    def _file(self, prompt_id: str, version: str) -> Path:
        return self.store / f"{prompt_id}__{version}.md"

    def list_ids(self) -> list[str]:
        return sorted(self._load_index().keys())

    def get(self, prompt_id: str, version: str | None = None) -> PromptRecord | None:
        index = self._load_index()
        entry = index.get(prompt_id)
        if not entry:
            return None
        version = version or entry.get("active_version")
        if not version:
            return None
        path = self._file(prompt_id, version)
        if not path.exists():
            return None
        meta = entry["versions"].get(version, {})
        return PromptRecord(
            prompt_id=prompt_id,
            prompt_type=meta.get("type", "task_prompt"),
            profile=meta.get("profile", "legacy"),
            content=path.read_text(encoding="utf-8"),
            variables=find_variables(path.read_text(encoding="utf-8")),
            version=version,
            status=meta.get("status", "active"),
            checksum=meta.get("checksum", ""),
            created_at=meta.get("createdAt", 0),
            created_by=meta.get("createdBy", "system"),
            change_note=meta.get("changeNote", ""),
        )

    def save_version(
        self,
        prompt_id: str,
        prompt_type: str,
        content: str,
        version: str,
        status: str,
        profile: str = "legacy",
        created_by: str = "system",
        change_note: str = "",
    ) -> PromptRecord:
        self._file(prompt_id, version).write_text(content, encoding="utf-8")
        index = self._load_index()
        entry = index.setdefault(prompt_id, {"versions": {}, "active_version": None})
        entry["versions"][version] = {
            "type": prompt_type,
            "profile": profile,
            "status": status,
            "checksum": checksum_of(content),
            "createdAt": time.time(),
            "createdBy": created_by,
            "changeNote": change_note,
        }
        if status == "active":
            entry["active_version"] = version
        self._save_index(index)
        return self.get(prompt_id, version)

    def publish(self, prompt_id: str, version: str) -> bool:
        index = self._load_index()
        entry = index.get(prompt_id)
        if not entry or version not in entry["versions"]:
            return False
        for ver in entry["versions"]:
            entry["versions"][ver]["status"] = (
                "archived" if ver != version else "active"
            )
        entry["active_version"] = version
        self._save_index(index)
        return True

    def history(self, prompt_id: str) -> list[dict]:
        entry = self._load_index().get(prompt_id, {})
        return [
            {"version": ver, **meta}
            for ver, meta in entry.get("versions", {}).items()
        ]


class PromptManager:
    def __init__(self, repo: PromptRepository | None = None):
        self.repo = repo or PromptRepository()

    def migrate_from_legacy(self, legacy_dir: Path) -> None:
        """Migrate existing md prompts as initial active versions (demo-v2.1)."""
        mapping = {
            "base_system": ("system_core", "system_core"),
            "audit": ("task_prompt", "audit"),
            "polish": ("task_prompt", "polish"),
            "style_adapt": ("task_prompt", "style_adapt"),
        }
        for filename, (ptype, pid) in mapping.items():
            src = legacy_dir / f"{filename}.md"
            if not src.exists():
                continue
            if self.repo.get(pid):
                continue
            self.repo.save_version(
                pid, ptype, src.read_text(encoding="utf-8"), "demo-v2.1", "active"
            )

    def snapshot(self, prompt_id: str) -> PromptRecord | None:
        """Immutable snapshot for a running request."""
        return self.repo.get(prompt_id)

    def compose(self, task: str) -> str:
        core = self.repo.get("system_core")
        task_rec = self.repo.get(task)
        parts = [p.content for p in (core, task_rec) if p]
        return "\n\n".join(parts)
