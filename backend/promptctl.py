"""Prompt management CLI backend. Prints no API keys or prompt secrets."""
from __future__ import annotations

import argparse
from pathlib import Path

from app.prompts.manager import (
    PromptManager,
    PromptRepository,
    validate_template,
)

_LEGACY_DIR = Path(__file__).resolve().parent / "app" / "prompts"


def _manager() -> PromptManager:
    manager = PromptManager(PromptRepository())
    manager.migrate_from_legacy(_LEGACY_DIR)
    return manager


def cmd_list(_args) -> None:
    manager = _manager()
    for prompt_id in manager.repo.list_ids():
        record = manager.repo.get(prompt_id)
        if record:
            print(f"{prompt_id} | type={record.prompt_type} | active={record.version}")


def cmd_show(args) -> None:
    record = _manager().repo.get(args.id, args.version)
    if not record:
        print("NOT FOUND")
        raise SystemExit(1)
    print(f"# {record.prompt_id} version={record.version} checksum={record.checksum[:12]}")
    print(record.content)


def cmd_draft(args) -> None:
    manager = _manager()
    current = manager.repo.get(args.id)
    if not current:
        print("NOT FOUND")
        raise SystemExit(1)
    version = args.version or (current.version + "-draft")
    manager.repo.save_version(
        args.id, current.prompt_type, current.content, version, "draft",
        change_note=args.note or "draft",
    )
    print(f"DRAFT {args.id} {version}")


def cmd_validate(args) -> None:
    manager = _manager()
    record = manager.repo.get(args.id, args.version)
    if not record:
        print("NOT FOUND")
        raise SystemExit(1)
    ok, errors = validate_template(record.content)
    if ok:
        print(f"VALID {args.id} {record.version}")
    else:
        for error in errors:
            print(f"ERROR {error}")
        raise SystemExit(1)


def cmd_publish(args) -> None:
    manager = _manager()
    record = manager.repo.get(args.id, args.version)
    if not record:
        print("NOT FOUND")
        raise SystemExit(1)
    ok, errors = validate_template(record.content)
    if not ok:
        print("REJECTED: " + "; ".join(errors))
        raise SystemExit(1)
    if manager.repo.publish(args.id, args.version):
        print(f"PUBLISHED {args.id} -> {args.version}")
    else:
        print("FAILED")
        raise SystemExit(1)


def cmd_rollback(args) -> None:
    manager = _manager()
    if manager.repo.publish(args.id, args.version):
        print(f"ROLLED BACK {args.id} -> {args.version}")
    else:
        print("FAILED")
        raise SystemExit(1)


def cmd_history(args) -> None:
    for item in _manager().repo.history(args.id):
        print(f"{item['version']} | status={item['status']} | checksum={item['checksum'][:12]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    show = sub.add_parser("show")
    show.add_argument("-Id", dest="id", required=True)
    show.add_argument("-Version", dest="version", default=None)
    draft = sub.add_parser("draft")
    draft.add_argument("-Id", dest="id", required=True)
    draft.add_argument("-Version", dest="version", default=None)
    draft.add_argument("-Note", dest="note", default=None)
    validate = sub.add_parser("validate")
    validate.add_argument("-Id", dest="id", required=True)
    validate.add_argument("-Version", dest="version", default=None)
    publish = sub.add_parser("publish")
    publish.add_argument("-Id", dest="id", required=True)
    publish.add_argument("-Version", dest="version", required=True)
    rollback = sub.add_parser("rollback")
    rollback.add_argument("-Id", dest="id", required=True)
    rollback.add_argument("-Version", dest="version", required=True)
    history = sub.add_parser("history")
    history.add_argument("-Id", dest="id", required=True)
    args = parser.parse_args()
    {
        "list": cmd_list,
        "show": cmd_show,
        "draft": cmd_draft,
        "validate": cmd_validate,
        "publish": cmd_publish,
        "rollback": cmd_rollback,
        "history": cmd_history,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
