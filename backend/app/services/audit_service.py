"""Audit orchestration: local rules first, then LLM, then merge + dedupe."""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field, ValidationError

from app.llm.base import LLMError, LLMOutputError, LLMProvider
from app.llm.factory import get_provider_for_task
from app.prompts import render_prompt
from app.rules.local_rules import describe_rules, load_config, run_local_rules
from app.schemas import (
    AuditIssue,
    AuditResponse,
    AuditSummary,
    IssueCategory,
    IssueSeverity,
    RiskLevel,
)
from app.services.common import validate_content
from app.services.llm_runner import run_json_task
from app.services.locator import locate_quote
from app.services.tokenizer import estimate_tokens

logger = logging.getLogger(__name__)

_SEVERITY_RANK = {IssueSeverity.critical: 0, IssueSeverity.warning: 1, IssueSeverity.info: 2}


class ModelIssue(BaseModel):
    category: IssueCategory
    severity: IssueSeverity
    exactQuote: str = Field(min_length=1)
    occurrence: int = Field(default=1, ge=1)
    reason: str = ""
    suggestion: str = ""
    replacement: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class ModelAuditSummary(BaseModel):
    riskLevel: RiskLevel = RiskLevel.low
    issueCount: int = 0
    overview: str = ""


class ModelAuditOutput(BaseModel):
    summary: ModelAuditSummary = Field(default_factory=ModelAuditSummary)
    issues: list[ModelIssue] = Field(default_factory=list)


async def _model_issues(content: str, provider: LLMProvider) -> tuple[list[AuditIssue], str]:
    rules_config = load_config()
    user_prompt = render_prompt(
        "audit", CONTENT=content, RULES=describe_rules(rules_config)
    )
    data = await run_json_task(provider, task="audit", user_prompt=user_prompt)
    try:
        parsed = ModelAuditOutput.model_validate(data)
    except ValidationError as exc:
        logger.warning(
            "模型审稿输出未通过Schema校验: %s",
            [(e.get("loc"), e.get("type")) for e in exc.errors()[:3]],
        )
        raise LLMOutputError("模型审稿结果未通过格式校验") from exc

    issues: list[AuditIssue] = []
    for index, item in enumerate(parsed.issues, start=1):
        start, end = locate_quote(content, item.exactQuote, item.occurrence)
        if start is None:
            logger.info("exactQuote无法定位，已保留问题但位置置空: %r", item.exactQuote[:40])
        issues.append(
            AuditIssue(
                id=f"model-{index}",
                category=item.category,
                severity=item.severity,
                exactQuote=item.exactQuote,
                occurrence=item.occurrence,
                start=start,
                end=end,
                reason=item.reason,
                suggestion=item.suggestion,
                replacement=item.replacement,
                confidence=item.confidence,
                source="model",
            )
        )
    return issues, parsed.summary.overview


def merge_issues(
    rule_issues: list[AuditIssue], model_issues: list[AuditIssue]
) -> list[AuditIssue]:
    """Merge rule + model issues, dedupe on (category, quote, occurrence).

    Local deterministic rules take precedence over model output.
    """
    seen = set()
    merged: list[AuditIssue] = []
    for issue in [*rule_issues, *model_issues]:
        key = (issue.category, issue.exactQuote, issue.occurrence)
        if key in seen:
            continue
        seen.add(key)
        merged.append(issue)
    return merged


def _sort_issues(issues: list[AuditIssue]) -> list[AuditIssue]:
    def key(issue: AuditIssue):
        located = issue.start is not None
        return (
            0 if located else 1,
            issue.start if located else 0,
            _SEVERITY_RANK.get(issue.severity, 3),
        )

    return sorted(issues, key=key)


def _risk_level(issues: list[AuditIssue]) -> RiskLevel:
    if any(issue.severity == IssueSeverity.critical for issue in issues):
        return RiskLevel.high
    if any(issue.severity == IssueSeverity.warning for issue in issues):
        return RiskLevel.medium
    return RiskLevel.low


async def run_audit(content: str) -> AuditResponse:
    text = validate_content(content)
    rule_issues = run_local_rules(text)
    provider = get_provider_for_task("audit")
    model_issues, overview = await _model_issues(text, provider)

    merged = merge_issues(rule_issues, model_issues)
    merged = _sort_issues(merged)
    for index, issue in enumerate(merged, start=1):
        issue.id = f"issue-{index}"

    if not overview:
        overview = (
            f"共发现{len(merged)}个问题，其中本地规则命中"
            f"{sum(1 for i in merged if i.source == 'rule')}个。"
        )
    summary = AuditSummary(
        riskLevel=_risk_level(merged), issueCount=len(merged), overview=overview
    )
    logger.info("审稿完成: 内容长度=%d 问题数=%d", len(text), len(merged))
    return AuditResponse(summary=summary, issues=merged)


async def run_chunked_audit(content: str) -> tuple[AuditResponse, dict]:
    """Audit a long document in chunks.

    Local rules run once on the full document; the model audits each chunk and
    chunk-local positions are converted to global offsets. Overlap duplicates
    are deduped by (category, exactQuote, global start).
    """
    from app.config import get_settings
    from app.services.chunker import chunk_text

    settings = get_settings()
    provider = get_provider_for_task("audit")
    rule_issues = run_local_rules(content)
    chunks = chunk_text(
        content,
        settings.audit_chunk_target_tokens,
        settings.audit_chunk_overlap_tokens,
    )
    completed = 0
    failed = 0
    model_issues: list[AuditIssue] = []
    for chunk in chunks:
        try:
            chunk_issues, _ = await _model_issues(chunk.text, provider)
        except LLMError:
            failed += 1
            continue
        completed += 1
        for issue in chunk_issues:
            if issue.start is not None:
                issue.start += chunk.start
            if issue.end is not None:
                issue.end += chunk.start
        model_issues.extend(chunk_issues)

    # Dedupe overlap by (category, exactQuote, global start).
    seen = set()
    deduped_model: list[AuditIssue] = []
    for issue in model_issues:
        key = (issue.category, issue.exactQuote, issue.start)
        if key in seen:
            continue
        seen.add(key)
        deduped_model.append(issue)

    merged = merge_issues(rule_issues, deduped_model)
    merged = _sort_issues(merged)
    for index, issue in enumerate(merged, start=1):
        issue.id = f"issue-{index}"

    summary = AuditSummary(
        riskLevel=_risk_level(merged),
        issueCount=len(merged),
        overview=f"分段审稿完成：{completed}/{len(chunks)} 个分段成功。",
    )
    meta = {
        "totalChunks": len(chunks),
        "completedChunks": completed,
        "failedChunks": failed,
        "estimatedTokens": estimate_tokens(content),
    }
    return AuditResponse(summary=summary, issues=merged), meta
