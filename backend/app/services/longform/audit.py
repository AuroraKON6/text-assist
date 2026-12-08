"""Longform audit orchestration (Document Context Compaction).

Builds a deterministic capsule, chunks by boundary, audits each chunk with the
model (positions mapped back to global offsets), runs local rules once on the
full document, and adds deterministic cross-section consistency issues. Overlap
duplicates are removed with the existing merge mechanism.
"""
from __future__ import annotations

import uuid

from app.config import get_settings
from app.llm.base import LLMError
from app.rules.local_rules import run_local_rules
from app.schemas import (
    AuditIssue,
    AuditResponse,
    AuditSummary,
    IssueCategory,
    IssueSeverity,
)
from app.services.audit_service import _model_issues, _risk_level, _sort_issues
from app.services.longform.budget import TokenBudgetManager
from app.services.longform.capsule import build_capsule
from app.services.longform.checkpoint import (
    CompactionCheckpoint,
    ModelSnapshot,
    PromptSnapshot,
)
from app.services.longform.chunker import chunk_longform
from app.services.longform.consistency import check_consistency
from app.services.longform.merge import merge_chunk_issues
from app.services.tokenizer import estimate_tokens


def _consistency_to_issues(raw: list[dict]) -> list[AuditIssue]:
    out = []
    for index, item in enumerate(raw, start=1):
        out.append(
            AuditIssue(
                id=f"global-{index}",
                category=IssueCategory(item["category"]),
                severity=IssueSeverity(item["severity"]),
                exactQuote=item["exactQuote"],
                occurrence=1,
                start=item["start"],
                end=item["end"],
                reason=item["reason"],
                suggestion=item["suggestion"],
                replacement=None,
                confidence=0.8,
                source="rule",
            )
        )
    return out


async def run_longform_audit(
    content: str,
    provider,
    context_window_tokens: int | None = None,
    chunk_target_tokens: int | None = None,
) -> tuple[AuditResponse, dict]:
    settings = get_settings()
    document_id = uuid.uuid4().hex
    capsule = build_capsule(content, document_id)
    budget = TokenBudgetManager(context_window_tokens).budget()
    target = chunk_target_tokens or budget.chunk_target_tokens
    max_chars = max(64, int(target / 1.5))
    boundary_chars = settings.boundary_context_tokens

    chunks = chunk_longform(content, capsule, max_chars, boundary_chars)
    snapshot = PromptSnapshot(
        profile=settings.prompt_profile, version="longform-v1", checksum="longform-v1"
    )
    checkpoint = CompactionCheckpoint.create(
        document_id=document_id,
        document_revision=1,
        text=content,
        capsule=capsule,
        prompt_snapshot=snapshot,
        model_snapshot=ModelSnapshot(
            profile=getattr(provider, "name", "mock"),
            context_window_tokens=budget.context_window_tokens,
            thinking_mode="auto",
        ),
        covered_range={"start": 0, "end": len(content)},
    )

    chunk_results = []
    completed = 0
    failed = 0
    for chunk in chunks:
        try:
            issues, _ = await _model_issues(chunk.content, provider)
        except LLMError:
            failed += 1
            continue
        completed += 1
        checkpoint.mark_chunk(chunk.sequence, {"issues": len(issues)})
        chunk_results.append((chunk.global_start, chunk.global_end, issues))

    model_issues = merge_chunk_issues(chunk_results)
    rule_issues = run_local_rules(content)
    consistency_issues = _consistency_to_issues(check_consistency(content, capsule))

    merged = rule_issues + consistency_issues + model_issues
    # dedupe across sources by (category, exactQuote, start)
    seen = set()
    deduped = []
    for issue in merged:
        key = (issue.category, issue.exactQuote, issue.start)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(issue)
    deduped = _sort_issues(deduped)
    for index, issue in enumerate(deduped, start=1):
        issue.id = f"issue-{index}"

    summary = AuditSummary(
        riskLevel=_risk_level(deduped),
        issueCount=len(deduped),
        overview=f"长文审稿：{completed}/{len(chunks)} 个分块成功，"
        f"全局一致性检查 {len(consistency_issues)} 项。",
    )
    meta = {
        "documentId": document_id,
        "totalChunks": len(chunks),
        "completedChunks": completed,
        "failedChunks": failed,
        "estimatedTokens": estimate_tokens(content),
        "checkpointId": checkpoint.checkpoint_id,
        "protectedFacts": len(capsule.protected_fact_ids()),
        "chunks": [
            {
                "sequence": c.sequence,
                "start": c.global_start,
                "end": c.global_end,
                "tokens": estimate_tokens(c.content),
            }
            for c in chunks
        ],
        "promptSnapshot": {
            "profile": snapshot.profile,
            "version": snapshot.version,
            "checksum": snapshot.checksum,
        },
        "styleCapsuleVersion": capsule.style_capsule_version,
    }
    return AuditResponse(summary=summary, issues=deduped), meta
