"""Longform real-model baseline evaluation (eval-only).

Adds eval-only knobs (--context-window-override / --chunk-target-tokens /
--max-http-requests) that do NOT touch production config and are NOT exposed
via the business API. Builds an immutable expected baseline BEFORE any model
call, runs the three fixed tasks with concurrency 1, enforces the HTTP budget,
and writes human boundary-review material. Never prints prompts/capsule/keys.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

from app.llm.base import LLMError
from app.llm.factory import get_provider_for_task
from app.llm.mock_provider import MockProvider
from app.services.longform.audit import run_longform_audit
from app.services.longform.capsule import build_capsule, checksum
from app.services.longform.consistency import check_consistency
from app.services.longform.rewrite import (
    run_longform_adapt,
    run_longform_polish,
)

_BACKEND = Path(__file__).resolve().parents[1]
_FIXTURE = _BACKEND / "tests" / "fixtures" / "long_tv_news.md"
_OUT = _BACKEND.parent / "docs" / "eval-results"


class CountingProvider:
    """Wraps a real provider to count HTTP requests and enforce a budget."""

    def __init__(self, inner, max_requests: int):
        self.inner = inner
        self.max_requests = max_requests
        self.calls = 0
        self.retries = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.latencies: list[float] = []
        self.name = getattr(inner, "name", "wrapped")

    async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
        if self.calls >= self.max_requests:
            raise LLMError("评测调用上限已达到，停止后续模型调用")
        self.calls += 1
        started = time.perf_counter()
        result = await self.inner.complete(
            system=system, user=user, json_mode=json_mode, enable_thinking=enable_thinking
        )
        self.latencies.append(time.perf_counter() - started)
        usage = getattr(self.inner, "usage", None)
        if usage:
            self.input_tokens = usage.get("input_tokens", 0)
            self.output_tokens = usage.get("output_tokens", 0)
            self.total_tokens = usage.get("total_tokens", 0)
        return result


def _retention(protected: list[str], text: str) -> tuple[int, int, list[str]]:
    kept = [p for p in protected if p and p in text]
    lost = [p for p in protected if p and p not in text]
    return len(kept), len(protected), lost


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, int(len(ordered) * 0.95) - 1)
    return ordered[index]


async def run(args) -> dict:
    text = _FIXTURE.read_text(encoding="utf-8")
    _OUT.mkdir(parents=True, exist_ok=True)

    # Immutable expected baseline, written BEFORE any model call.
    capsule = build_capsule(text, "baseline")
    expected = {
        "sourceChecksum": checksum(text),
        "protectedFacts": [f.exact_text for f in capsule.fact_ledger],
        "protectedEntities": [e.canonical_name for e in capsule.entity_ledger],
        "protectedQuotes": [q.quote for q in capsule.quote_ledger],
        "expectedContradictions": sorted(
            {i["subtype"] for i in check_consistency(text, capsule)}
        ),
        "expectedTerminology": ["春江计划"],
    }
    (_OUT / "longform-expected.json").write_text(
        json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    inner = (
        MockProvider()
        if args.provider == "mock"
        else get_provider_for_task("longform_audit")
    )
    provider = CountingProvider(inner, args.max_http_requests)

    report: dict = {"provider": args.provider, "tasks": {}}

    # Task 1: longform-audit
    audit_resp, audit_meta = await run_longform_audit(
        text, provider, args.context_window_override, args.chunk_target_tokens
    )
    located = [i for i in audit_resp.issues if i.start is not None
               and text[i.start:i.end] == i.exactQuote]
    report["tasks"]["longform-audit"] = {
        "modelCalls": provider.calls,
        "chunks": audit_meta["totalChunks"],
        "completedChunks": audit_meta["completedChunks"],
        "issueCount": audit_resp.summary.issueCount,
        "locateRate": round(len(located) / max(1, len(audit_resp.issues)), 3),
        "contradictionHit": any("不一致" in i.reason for i in audit_resp.issues),
        "promptSnapshot": audit_meta["promptSnapshot"],
        "styleCapsuleVersion": audit_meta["styleCapsuleVersion"],
        "chunkRanges": audit_meta["chunks"],
    }

    # Task 2: longform-polish-light
    polished, polish_meta = await run_longform_polish(
        text, provider, "light", args.context_window_override, args.chunk_target_tokens
    )
    fk, ft, flost = _retention(expected["protectedFacts"], polished)
    ek, et, elost = _retention(expected["protectedEntities"], polished)
    qk, qt, qlost = _retention(expected["protectedQuotes"], polished)
    report["tasks"]["longform-polish-light"] = {
        "modelCalls": provider.calls,
        "chunks": polish_meta["totalChunks"],
        "missingChunks": polish_meta["missingChunks"],
        "factsKept": fk, "factsTotal": ft, "factsLost": flost,
        "entitiesKept": ek, "entitiesTotal": et, "entitiesLost": elost,
        "quotesKept": qk, "quotesTotal": qt, "quotesLost": qlost,
        "styleDrift": polish_meta["styleDrift"],
        "promptSnapshot": polish_meta["promptSnapshot"],
        "styleCapsuleVersion": polish_meta["styleCapsuleVersion"],
        "chunkRanges": polish_meta["chunks"],
    }

    # Task 3: longform-adapt (single platform)
    adapted, adapt_meta = await run_longform_adapt(
        text, provider, "tv_news", args.context_window_override, args.chunk_target_tokens
    )
    ak, at, alost = _retention(expected["protectedFacts"], adapted)
    report["tasks"]["longform-adapt"] = {
        "modelCalls": provider.calls,
        "platform": "tv_news",
        "chunks": adapt_meta["totalChunks"],
        "missingChunks": adapt_meta["missingChunks"],
        "factsKept": ak, "factsTotal": at, "factsLost": alost,
        "styleDrift": adapt_meta["styleDrift"],
        "targetStyleProfile": adapt_meta["targetStyleProfile"],
        "promptSnapshot": adapt_meta["promptSnapshot"],
        "styleCapsuleVersion": adapt_meta["styleCapsuleVersion"],
    }

    report["totals"] = {
        "successfulModelCalls": provider.calls,
        "totalHttpRequests": provider.calls,
        "retries": provider.retries,
        "inputTokens": provider.input_tokens,
        "outputTokens": provider.output_tokens,
        "totalTokens": provider.total_tokens,
        "avgLatencyMs": round(sum(provider.latencies) / max(1, len(provider.latencies)) * 1000, 1),
        "p95LatencyMs": round(_p95(provider.latencies) * 1000, 1),
        "estimatedDocTokens": audit_meta["estimatedTokens"],
    }

    # Boundary human-review material (only small boundary snippets).
    lines = ["# 长文分块边界人工验收", ""]
    for chunk in audit_meta["chunks"]:
        s, e = chunk["start"], chunk["end"]
        tail = text[max(0, s - 40):s].replace("\n", " ")
        head = text[e:e + 40].replace("\n", " ")
        lines.append(f"## 分块 {chunk['sequence']} (tokens={chunk['tokens']})")
        lines.append(f"- 上一块结尾: …{tail}")
        lines.append(f"- 下一块开头: {head}…")
        lines.append("")
    (_OUT / "longform-boundaries.md").write_text("\n".join(lines), encoding="utf-8")
    (_OUT / "longform-results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["mock", "configured"], default="mock")
    parser.add_argument("--context-window-override", type=int, default=None)
    parser.add_argument("--chunk-target-tokens", type=int, default=None)
    parser.add_argument("--max-http-requests", type=int, default=14)
    args = parser.parse_args()
    report = asyncio.run(run(args))
    print(json.dumps(report["totals"], ensure_ascii=False, indent=2))
    for task, data in report["tasks"].items():
        print(f"[{task}] chunks={data.get('chunks')} calls-so-far={data.get('modelCalls')}")


if __name__ == "__main__":
    main()
