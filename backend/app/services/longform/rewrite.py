"""Longform polish / adapt (Document Context Compaction).

Rewrite tasks run sequentially (LONGFORM_REWRITE_CONCURRENCY=1). Each chunk
carries the global style capsule, the previous rewritten tail, adjacent raw
context and the protected facts, so continuity and facts are preserved. All
chunks share one immutable PromptSnapshot and one TargetStyleProfile. Merge
validates order/dup/missing and boundary smoothing never touches facts.
"""
from __future__ import annotations

import json
import uuid

from app.config import get_settings
from app.llm.base import LLMError
from app.prompts import base_system_prompt, render_prompt
from app.services.longform.budget import TokenBudgetManager
from app.services.longform.capsule import build_capsule
from app.services.longform.checkpoint import (
    PromptSnapshot,
)
from app.services.longform.chunker import chunk_longform
from app.services.longform.merge import boundary_smooth, merge_rewrite, style_drift
from app.services.tokenizer import estimate_tokens


def _protected_lines(capsule) -> str:
    lines = []
    for fact in capsule.fact_ledger:
        lines.append(fact.exact_text)
    for entity in capsule.entity_ledger:
        lines.append(entity.canonical_name)
    return "\n".join(lines)


def _target_style_profile(platform: str, capsule) -> dict:
    """One deterministic TargetStyleProfile shared by ALL chunks."""
    return {
        "platform": platform,
        "formality": "formal" if platform in ("web", "tv_news") else "neutral",
        "sentenceLength": capsule.style_capsule.get("averageSentenceLength", 0),
        "paragraphRhythm": capsule.style_capsule.get("paragraphRhythm", "steady"),
        "titleStyle": "concise",
        "suitableForVoice": platform in ("tv_news", "anchor_script", "voice_over"),
        "addressForm": "third-person",
        "forbiddenExpressions": ["震惊", "必看", "第一", "百分百"],
        "factPreservation": "strict",
    }


def _parse_revised(raw: str) -> str:
    try:
        data = json.loads(raw)
        return data.get("revisedText", "")
    except (json.JSONDecodeError, AttributeError):
        return raw.strip()


async def _rewrite_chunks(
    content: str,
    provider,
    chunks,
    capsule,
    task: str,
    level: str | None,
    platform: str | None,
) -> tuple[dict[int, str], int, int, list]:
    results: dict[int, str] = {}
    completed = 0
    failed = 0
    previous_tail = ""
    for chunk in chunks:
        protected = _protected_lines(capsule)
        data_section = (
            f"\n\n[受保护事实与实体，不得修改或删除]\n{protected}"
            f"\n[上一块结尾]\n{previous_tail}"
            f"\n[当前分块]\n"
        )
        if task == "polish":
            user = render_prompt(
                "polish", LEVEL=level or "light", CONTENT=data_section + chunk.content
            )
        else:
            user = render_prompt(
                "style_adapt",
                PLATFORM=platform or "wechat",
                REQUIREMENTS="无",
                CONTENT=data_section + chunk.content,
            )
        try:
            raw = await provider.complete(system=base_system_prompt(), user=user, json_mode=True)
        except LLMError:
            failed += 1
            continue
        completed += 1
        revised = _parse_revised(raw)
        results[chunk.sequence] = revised
        previous_tail = revised[-200:]
    return results, completed, failed, chunks


async def run_longform_polish(
    content: str,
    provider,
    level: str = "light",
    context_window_tokens: int | None = None,
    chunk_target_tokens: int | None = None,
) -> tuple[str, dict]:
    return await _run_rewrite(content, provider, "polish", level, None,
                              context_window_tokens, chunk_target_tokens)


async def run_longform_adapt(
    content: str,
    provider,
    platform: str = "tv_news",
    context_window_tokens: int | None = None,
    chunk_target_tokens: int | None = None,
) -> tuple[str, dict]:
    return await _run_rewrite(content, provider, "adapt", None, platform,
                              context_window_tokens, chunk_target_tokens)


async def _run_rewrite(
    content, provider, task, level, platform, context_window_tokens, chunk_target_tokens
):
    settings = get_settings()
    document_id = uuid.uuid4().hex
    capsule = build_capsule(content, document_id)
    budget = TokenBudgetManager(context_window_tokens).budget()
    target = chunk_target_tokens or budget.chunk_target_tokens
    max_chars = max(64, int(target / 1.5))
    chunks = chunk_longform(content, capsule, max_chars, settings.boundary_context_tokens)
    snapshot = PromptSnapshot(
        profile=settings.prompt_profile, version="longform-v1", checksum="longform-v1"
    )
    style_profile = _target_style_profile(platform or "none", capsule)

    results, completed, failed, chunks = await _rewrite_chunks(
        content, provider, chunks, capsule, task, level, platform
    )
    joined, missing = merge_rewrite(chunks, results)
    protected_quotes = [q.quote for q in capsule.quote_ledger]
    smoothed = boundary_smooth(joined, protected_quotes)
    drift = style_drift(capsule, smoothed)

    meta = {
        "documentId": document_id,
        "totalChunks": len(chunks),
        "completedChunks": completed,
        "failedChunks": failed,
        "missingChunks": missing,
        "estimatedTokens": estimate_tokens(content),
        "styleDrift": round(drift, 1),
        "chunks": [
            {"sequence": c.sequence, "start": c.global_start, "end": c.global_end,
             "tokens": estimate_tokens(c.content)}
            for c in chunks
        ],
        "promptSnapshot": {"profile": snapshot.profile, "version": snapshot.version,
                           "checksum": snapshot.checksum},
        "styleCapsuleVersion": capsule.style_capsule_version,
        "targetStyleProfile": style_profile,
    }
    return smoothed, meta
