"""Evaluation runner.

Usage:
    python -m evals.runner                      # Mock，默认最多12个案例，不产生费用
    python -m evals.runner --limit 5
    python -m evals.runner --provider configured --limit 12   # 显式调用真实模型

The runner never retries a failed case and keeps concurrency at 1 by default
to avoid rate limits and unexpected cost. Reports store structured metrics
and case ids only — no article content, prompts or raw model responses.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMError, LLMProvider
from app.llm.factory import resolve_protocol, set_provider
from app.llm.mock_provider import MockProvider
from app.llm.openai_provider import OpenAICompatibleProvider
from app.schemas import AdaptResponse, AuditResponse, Platform, PolishResponse
from app.services import llm_runner
from app.services.adapt_service import run_adapt
from app.services.audit_service import run_audit
from app.services.polish_service import run_polish
from evals import scoring

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
RESULTS_DIR = Path(__file__).resolve().parents[1] / "eval_results"
DEFAULT_LIMIT = 12


def load_cases() -> list[dict]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def build_provider(name: str) -> LLMProvider:
    if name == "mock":
        return MockProvider()
    if name == "configured":
        settings = get_settings()
        missing = [
            variable
            for variable, value in (
                ("LLM_BASE_URL", settings.llm_base_url),
                ("LLM_API_KEY", settings.llm_api_key),
                ("LLM_MODEL", settings.llm_model),
            )
            if not value
        ]
        if missing:
            raise SystemExit(
                "真实模型配置不完整，缺少环境变量："
                + ", ".join(missing)
                + "。请在 backend/.env 中填写后重试（不要把 Key 粘贴到聊天、日志或代码中）。"
            )
        protocol = resolve_protocol(settings.llm_base_url, settings.llm_protocol)
        if protocol == "anthropic":
            return AnthropicProvider(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        return OpenAICompatibleProvider(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
            json_mode_policy=settings.llm_json_mode,
        )
    raise SystemExit(f"未知的 provider: {name}（支持 mock | configured）")


async def run_case(case: dict, thinking_mode: str) -> dict[str, Any]:
    metrics: dict[str, Any] = {
        "id": case["id"],
        "task": case["task"],
        "thinkingMode": thinking_mode,
        "schemaOk": False,
        "passed": False,
        "errorType": None,
        "latencyMs": 0.0,
    }
    started = time.perf_counter()
    try:
        if case["task"] == "audit":
            resp = await run_audit(case["content"])
            metrics["schemaOk"] = isinstance(resp, AuditResponse)
            metrics.update(scoring.score_audit(case, resp, case["content"]))
        elif case["task"] == "polish":
            resp = await run_polish(case["content"], case["level"])
            metrics["schemaOk"] = isinstance(resp, PolishResponse)
            metrics.update(scoring.score_polish(case, resp, case["content"]))
        elif case["task"] == "adapt":
            resp = await run_adapt(
                case["content"], Platform(case["platform"]), case.get("requirements", "")
            )
            metrics["schemaOk"] = isinstance(resp, AdaptResponse)
            metrics.update(scoring.score_adapt(case, resp, case["content"]))
        else:
            metrics["errorType"] = "UnknownTask"
    except LLMError:
        metrics["errorType"] = "LLMError"
    except Exception as exc:  # noqa: BLE001 单案例失败后继续运行其他案例
        metrics["errorType"] = type(exc).__name__
    metrics["latencyMs"] = round((time.perf_counter() - started) * 1000, 1)
    return metrics


def summarize(provider_name: str, metrics_list: list[dict], provider: LLMProvider) -> dict:
    total = len(metrics_list)
    schema_ok = sum(1 for m in metrics_list if m["schemaOk"])
    passed = sum(1 for m in metrics_list if m.get("passed"))

    locate_rates = [m["locateRate"] for m in metrics_list if m.get("locateRate") is not None]
    required_cases = [m for m in metrics_list if m.get("requiredTotal")]
    required_hit = sum(
        1 for m in required_cases if m.get("requiredMissedCount", 0) == 0
    )
    false_positive_cases = sum(1 for m in metrics_list if m.get("categoryViolations"))
    fact_cases = [m for m in metrics_list if "factsKept" in m]
    facts_kept = sum(1 for m in fact_cases if m["factsKept"])

    latencies = sorted(m["latencyMs"] for m in metrics_list)
    avg_latency = round(sum(latencies) / total, 1) if total else 0.0
    p95_latency = latencies[max(0, math.ceil(0.95 * total) - 1)] if total else 0.0

    tokens = None
    if getattr(provider, "usage_available", False):
        tokens = dict(provider.usage)

    return {
        "provider": provider_name,
        "total": total,
        "schemaOk": schema_ok,
        "schemaRate": round(schema_ok / total, 3) if total else None,
        "passed": passed,
        "locateRate": round(sum(locate_rates) / len(locate_rates), 3)
        if locate_rates
        else None,
        "requiredHitRate": round(required_hit / len(required_cases), 3)
        if required_cases
        else None,
        "falsePositiveCases": false_positive_cases,
        "factsKeptRate": round(facts_kept / len(fact_cases), 3) if fact_cases else None,
        "avgLatencyMs": avg_latency,
        "p95LatencyMs": p95_latency,
        "tokens": tokens,
    }


def _print_summary(summary: dict, metrics_list: list[dict]) -> None:
    print("=" * 62)
    print(f"评测完成 provider={summary['provider']}")
    print(f"  总案例数        : {summary['total']}")
    print(f"  通过数          : {summary['passed']}")
    print(f"  Schema成功率    : {summary['schemaRate']}")
    print(f"  引用定位率      : {summary['locateRate']}")
    print(f"  必须问题命中率  : {summary['requiredHitRate']}")
    print(f"  误报案例数      : {summary['falsePositiveCases']}")
    print(f"  事实保持率      : {summary['factsKeptRate']}")
    print(f"  平均响应(ms)    : {summary['avgLatencyMs']}")
    print(f"  P95响应(ms)     : {summary['p95LatencyMs']}")
    if summary["tokens"]:
        tokens = summary["tokens"]
        print(
            "  Token用量       : input={input_tokens} output={output_tokens}"
            " total={total_tokens}".format(**tokens)
        )
    else:
        print("  Token用量       : 供应商未返回usage，无法统计")
    print("-" * 62)
    for m in metrics_list:
        status = "PASS" if m.get("passed") else "FAIL"
        detail = m.get("errorType") or ""
        print(f"  [{status}] {m['id']:<28} {m['latencyMs']:>8.1f}ms {detail}")
    print("=" * 62)


def main(argv: list[str] | None = None, provider: LLMProvider | None = None) -> dict:
    parser = argparse.ArgumentParser(description="文本智能辅助工具评测")
    parser.add_argument(
        "--provider",
        choices=["mock", "configured"],
        default="mock",
        help="默认 mock，不产生真实模型费用；configured 需要完整的环境变量配置",
    )
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="最多执行的案例数")
    parser.add_argument("--concurrency", type=int, default=1, help="并发数，默认1")
    parser.add_argument(
        "--case-id",
        dest="case_ids",
        action="append",
        default=None,
        help="按ID选择案例，可重复使用；只能选择cases.json中已有的ID",
    )
    parser.add_argument(
        "--thinking-mode",
        choices=["auto", "on", "off"],
        default="auto",
        help="本次评测的思考模式覆盖：auto=按环境变量分任务设置；on/off=强制选中案例",
    )
    parser.add_argument("--no-report", action="store_true", help="不保存报告文件")
    args = parser.parse_args(argv)

    cases = load_cases()
    if args.case_ids:
        known_ids = {case["id"] for case in cases}
        unknown = [case_id for case_id in args.case_ids if case_id not in known_ids]
        if unknown:
            # 在发起任何模型请求前退出
            raise SystemExit("未知的案例ID：" + ", ".join(unknown))
        selected = set(args.case_ids)
        cases = [case for case in cases if case["id"] in selected]
    if args.limit > 0:
        cases = cases[: args.limit]

    if provider is None:
        provider = build_provider(args.provider)
    set_provider(provider)

    if args.thinking_mode in ("on", "off") and isinstance(provider, AnthropicProvider):
        raise SystemExit(
            "配置错误：Anthropic 协议不支持 enable_thinking 参数，"
            "--thinking-mode on/off 不能与 anthropic 协议一起使用"
        )
    llm_runner.set_thinking_override(
        args.thinking_mode if args.thinking_mode in ("on", "off") else None
    )

    async def run_all() -> list[dict]:
        semaphore = asyncio.Semaphore(max(1, args.concurrency))

        async def guarded(case: dict) -> dict:
            async with semaphore:
                return await run_case(case, args.thinking_mode)

        return list(await asyncio.gather(*(guarded(case) for case in cases)))

    try:
        metrics_list = asyncio.run(run_all())
    finally:
        llm_runner.set_thinking_override(None)
    summary = summarize(args.provider, metrics_list, provider)
    summary["thinkingMode"] = args.thinking_mode
    _print_summary(summary, metrics_list)

    report = {"summary": summary, "cases": metrics_list}
    if not args.no_report:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        path = RESULTS_DIR / f"report_{args.provider}_{timestamp}.json"
        path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"报告已保存: {path}")
    return report


if __name__ == "__main__":
    main()
