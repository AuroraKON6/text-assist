"""Model dispatcher CLI. Prints no API keys or full base URLs."""
from __future__ import annotations

import argparse
import asyncio
import os

from app.llm.factory import ProviderFactory
from app.services import model_router


def _mask(url: str) -> str:
    return url[:12] + "…" if len(url) > 12 else "…"


def _base(profile: dict) -> str:
    return os.environ.get(profile.get("baseUrlEnv") or profile.get("base_url_env", ""), "")


def _key(profile: dict) -> str:
    return os.environ.get(profile.get("apiKeyEnv") or profile.get("api_key_env", ""), "")


def cmd_list(_args) -> None:
    for profile_id, profile in model_router.load_registry().get("profiles", {}).items():
        print(
            f"{profile_id} | {profile.get('displayName','')} | "
            f"vendor={profile.get('vendor','')} | style={profile.get('thinkingParameterStyle','')} | "
            f"enabled={profile.get('enabled', True)} | "
            f"base={_mask(_base(profile))} | key={'yes' if _key(profile) else 'NO'}"
        )


def cmd_profiles(_args) -> None:
    cmd_list(_args)


def cmd_status(_args) -> None:
    for task, profile in model_router.route_snapshot().items():
        print(f"{task} -> {profile}")


def cmd_validate(_args) -> None:
    for task, profile in model_router.route_snapshot().items():
        ok, reason = model_router.validate_profile(profile or "")
        print(f"{task} -> {profile} : {'OK' if ok else reason}")


def cmd_test(args) -> None:
    ok, reason = model_router.validate_profile(args.profile)
    if not ok:
        print(f"REJECTED: {reason}")
        raise SystemExit(1)
    provider = ProviderFactory.from_profile(args.profile, "audit")
    try:
        asyncio.run(provider.preflight())
        print(f"PREFLIGHT OK {args.profile}")
    except Exception as exc:  # noqa: BLE001
        print(f"PREFLIGHT FAILED {args.profile}: {type(exc).__name__}")
        raise SystemExit(1)


def cmd_switch(args) -> None:
    ok, message = model_router.set_route(args.task, args.profile)
    if not ok:
        print(f"REJECTED: {message}")
        raise SystemExit(1)
    print(f"UPDATED task={args.task} {message}")


def cmd_switch_all(args) -> None:
    ok, message = model_router.switch_all(args.provider)
    if not ok:
        print(f"REJECTED: {message}")
        raise SystemExit(1)
    print(f"UPDATED {message}")


def cmd_history(_args) -> None:
    for item in model_router.history():
        print(
            f"v{item['routeVersion']} | prev={item['previousVersion']} | "
            f"reason={item['reason']} | checksum={item['checksum']}"
        )


def cmd_rollback(_args) -> None:
    ok, message = model_router.rollback()
    if not ok:
        print(f"REJECTED: {message}")
        raise SystemExit(1)
    print(f"UPDATED {message}")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("profiles")
    sub.add_parser("status")
    sub.add_parser("validate")
    test_p = sub.add_parser("test")
    test_p.add_argument("-Profile", dest="profile", required=True)
    switch_p = sub.add_parser("switch")
    switch_p.add_argument("-Task", dest="task", required=True)
    switch_p.add_argument("-Profile", dest="profile", required=True)
    switch_all_p = sub.add_parser("switch-all")
    switch_all_p.add_argument("-Provider", dest="provider", required=True)
    sub.add_parser("history")
    sub.add_parser("rollback")
    args = parser.parse_args()
    {
        "list": cmd_list, "profiles": cmd_profiles, "status": cmd_status,
        "validate": cmd_validate, "test": cmd_test, "switch": cmd_switch,
        "switch-all": cmd_switch_all, "history": cmd_history, "rollback": cmd_rollback,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
