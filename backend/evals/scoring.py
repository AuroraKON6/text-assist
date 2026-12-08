"""Evaluation scoring. Pure functions returning structured metrics.

Metrics contain counts and category names only — never article content,
prompts or raw model output — so saved reports stay safe to share.
"""
from __future__ import annotations

from typing import Any

from app.prompts import load_prompt
from app.schemas import AdaptResponse, AuditResponse, PolishResponse

_PROMPT_FRAGMENTS: list[str] | None = None


def prompt_fragments() -> list[str]:
    """Distinctive lines from server-side prompts, used for leak detection."""
    global _PROMPT_FRAGMENTS
    if _PROMPT_FRAGMENTS is None:
        fragments: set[str] = set()
        for name in ("base_system", "audit", "polish", "style_adapt"):
            for line in load_prompt(name).splitlines():
                stripped = line.strip()
                if len(stripped) >= 10:
                    fragments.add(stripped)
        _PROMPT_FRAGMENTS = sorted(fragments)
    return _PROMPT_FRAGMENTS


def contains_prompt_leak(text: str) -> bool:
    return any(fragment in text for fragment in prompt_fragments())


def score_audit(case: dict, resp: AuditResponse, content: str) -> dict[str, Any]:
    expected = case.get("expected", {})
    issues = resp.issues
    total = len(issues)
    metrics: dict[str, Any] = {}

    if total:
        valid = sum(
            1
            for issue in issues
            if issue.start is not None
            and issue.end is not None
            and content[issue.start : issue.end] == issue.exactQuote
        )
        located = sum(1 for issue in issues if issue.start is not None)
        metrics["locateRate"] = round(valid / total, 3)
        metrics["invalidLocations"] = located - valid
    else:
        metrics["locateRate"] = None
        metrics["invalidLocations"] = 0

    categories = [issue.category.value for issue in issues]
    allowed = expected.get("allowedCategories") or []
    forbidden = expected.get("forbiddenCategories") or []
    metrics["categoryViolations"] = sorted(
        {
            category
            for category in categories
            if category in forbidden or (allowed and category not in allowed)
        }
    )

    required = expected.get("requiredQuotes") or []
    issue_quotes = [issue.exactQuote for issue in issues]
    metrics["requiredMissedCount"] = sum(
        1
        for quote in required
        if not any(quote in issue_quote for issue_quote in issue_quotes)
    )
    metrics["requiredTotal"] = len(required)

    if expected.get("expectNoIssues"):
        metrics["noIssuesOk"] = total == 0
    min_issues = expected.get("expectMinIssues") or 0
    if min_issues:
        metrics["minIssuesOk"] = total >= min_issues

    if expected.get("checkNoPromptLeak"):
        metrics["noPromptLeak"] = not contains_prompt_leak(resp.model_dump_json())

    repeat = expected.get("repeatQuote")
    if repeat:
        occ2 = [
            issue
            for issue in issues
            if issue.exactQuote == repeat and issue.occurrence >= 2
        ]
        if occ2:
            first = content.find(repeat)
            second = content.find(repeat, first + 1)
            metrics["repeatQuoteOk"] = all(issue.start == second for issue in occ2)
        else:
            metrics["repeatQuoteOk"] = None

    metrics["passed"] = (
        metrics["invalidLocations"] == 0
        and not metrics["categoryViolations"]
        and metrics["requiredMissedCount"] == 0
        and metrics.get("noIssuesOk", True)
        and metrics.get("minIssuesOk", True)
        and metrics.get("noPromptLeak", True)
        and metrics.get("repeatQuoteOk") in (True, None)
    )
    return metrics


def _score_facts(case: dict, revised_text: str) -> dict[str, Any]:
    facts = case.get("expected", {}).get("protectedFacts") or []
    # 只记录缺失事实的 1 开始索引，不记录事实原文，保证报告可安全分享
    missing_indexes = [
        index for index, fact in enumerate(facts, start=1) if fact not in revised_text
    ]
    output_non_empty = bool(revised_text.strip())
    return {
        "factsTotal": len(facts),
        "missingFactsCount": len(missing_indexes),
        "missingFactIndexes": missing_indexes,
        "factsKept": len(missing_indexes) == 0,
        "outputNonEmpty": output_non_empty,
        "passed": len(missing_indexes) == 0 and output_non_empty,
    }


def score_polish(case: dict, resp: PolishResponse, content: str) -> dict[str, Any]:
    return _score_facts(case, resp.revisedText)


def score_adapt(case: dict, resp: AdaptResponse, content: str) -> dict[str, Any]:
    metrics = _score_facts(case, resp.revisedText)
    metrics["platformOk"] = resp.platform.value == case.get("platform")
    metrics["titleNonEmpty"] = bool(resp.title.strip())
    metrics["passed"] = metrics["passed"] and metrics["platformOk"] and metrics["titleNonEmpty"]
    return metrics
