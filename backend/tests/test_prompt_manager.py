from pathlib import Path

from app.prompts.manager import (
    PromptManager,
    PromptRepository,
    validate_template,
)

LEGACY = Path(__file__).resolve().parents[1] / "app" / "prompts"


def _manager(tmp_path) -> PromptManager:
    return PromptManager(PromptRepository(tmp_path))


def test_template_unknown_variable_rejected():
    ok, errors = validate_template("你好 {{NOT_A_VAR}}")
    assert not ok
    assert any("未知" in e for e in errors)


def test_template_missing_required_rejected():
    ok, errors = validate_template("没有变量的模板", required_vars=["CONTENT"])
    assert not ok
    assert any("缺少" in e for e in errors)


def test_template_valid():
    ok, errors = validate_template("稿件：{{CONTENT}} 规则：{{RULES}}")
    assert ok and not errors


def test_migration_creates_active_versions(tmp_path):
    manager = _manager(tmp_path)
    manager.migrate_from_legacy(LEGACY)
    assert manager.repo.get("audit") is not None
    assert manager.repo.get("audit").version == "demo-v2.1"
    assert manager.repo.get("system_core") is not None


def test_draft_not_active_until_publish(tmp_path):
    manager = _manager(tmp_path)
    manager.migrate_from_legacy(LEGACY)
    current = manager.repo.get("audit")
    manager.repo.save_version(
        "audit", "task_prompt", current.content + "\n新规则 {{CONTENT}}",
        "demo-v2.2", "draft",
    )
    # 草稿不生效
    assert manager.repo.get("audit").version == "demo-v2.1"
    # 发布后原子切换
    assert manager.repo.publish("audit", "demo-v2.2")
    assert manager.repo.get("audit").version == "demo-v2.2"
    # 回滚
    assert manager.repo.publish("audit", "demo-v2.1")
    assert manager.repo.get("audit").version == "demo-v2.1"


def test_snapshot_immutable_across_publish(tmp_path):
    manager = _manager(tmp_path)
    manager.migrate_from_legacy(LEGACY)
    snapshot = manager.snapshot("audit")
    assert snapshot.version == "demo-v2.1"
    current = manager.repo.get("audit")
    manager.repo.save_version("audit", "task_prompt", current.content, "v9", "draft")
    manager.repo.publish("audit", "v9")
    # 正在执行的请求仍使用旧快照
    assert snapshot.version == "demo-v2.1"
    # 新请求使用新版本
    assert manager.repo.get("audit").version == "v9"


def test_checksum_recorded(tmp_path):
    manager = _manager(tmp_path)
    manager.migrate_from_legacy(LEGACY)
    record = manager.repo.get("audit")
    assert record.checksum
    assert len(record.checksum) == 64


def test_no_api_key_in_store(tmp_path):
    manager = _manager(tmp_path)
    manager.migrate_from_legacy(LEGACY)
    for path in tmp_path.rglob("*.md"):
        content = path.read_text(encoding="utf-8")
        assert "sk-" not in content
        assert "LLM_API_KEY" not in content
