"""Deterministic local rules executed before the LLM call.

Rules are driven by ``rules_config.json`` so that sensitive terms, banned
expressions and privacy patterns are never hard-coded in business logic.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.schemas import AuditIssue, IssueCategory, IssueSeverity

logger = logging.getLogger(__name__)

_CONFIG_PATH = Path(__file__).resolve().parent / "rules_config.json"


@dataclass
class PrivacyPattern:
    name: str
    pattern: str
    severity: str = "warning"
    reason: str = ""
    suggestion: str = ""


@dataclass
class BannedExpression:
    text: str
    replacement: str | None = None


@dataclass
class RulesConfig:
    sensitive_terms: list[str] = field(default_factory=list)
    banned_expressions: list[BannedExpression] = field(default_factory=list)
    max_paragraph_length: int = 300
    repeated_punctuation_pattern: str = r"([。！？，、；：!?.,;:])\1{1,}"
    privacy_patterns: list[PrivacyPattern] = field(default_factory=list)


def load_config(path: Path = _CONFIG_PATH) -> RulesConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return RulesConfig()
    privacy_patterns: list[PrivacyPattern] = []
    for item in raw.get("privacy_patterns", []):
        if not isinstance(item, dict) or not item.get("pattern"):
            continue
        privacy_patterns.append(
            PrivacyPattern(
                name=str(item.get("name", "")),
                pattern=str(item["pattern"]),
                severity=str(item.get("severity", "warning")),
                reason=str(item.get("reason", "")),
                suggestion=str(item.get("suggestion", "")),
            )
        )
    # 禁用表达兼容旧字符串配置与新对象配置（{"text","replacement"}）
    banned_expressions: list[BannedExpression] = []
    for item in raw.get("banned_expressions", []):
        if isinstance(item, str):
            if item:
                banned_expressions.append(BannedExpression(text=item))
        elif isinstance(item, dict) and item.get("text"):
            replacement = item.get("replacement")
            banned_expressions.append(
                BannedExpression(
                    text=str(item["text"]),
                    replacement=None if replacement is None else str(replacement),
                )
            )
    return RulesConfig(
        sensitive_terms=list(raw.get("sensitive_terms", [])),
        banned_expressions=banned_expressions,
        max_paragraph_length=int(raw.get("max_paragraph_length", 300)),
        repeated_punctuation_pattern=str(
            raw.get("repeated_punctuation_pattern", RulesConfig.repeated_punctuation_pattern)
        ),
        privacy_patterns=privacy_patterns,
    )


def _make_issue(
    idx: int,
    *,
    category: IssueCategory,
    severity: IssueSeverity,
    quote: str,
    occurrence: int,
    start: int,
    end: int,
    reason: str,
    suggestion: str,
    replacement: str | None = None,
) -> AuditIssue:
    return AuditIssue(
        id=f"rule-{idx}",
        category=category,
        severity=severity,
        exactQuote=quote,
        occurrence=occurrence,
        start=start,
        end=end,
        reason=reason,
        suggestion=suggestion,
        replacement=replacement,
        confidence=1.0,
        source="rule",
    )


def _occurrence_of(content: str, quote: str, match_start: int) -> int:
    """1-based occurrence index of ``quote`` at ``match_start``."""
    occurrence = 0
    index = content.find(quote)
    while index != -1:
        occurrence += 1
        if index == match_start:
            return occurrence
        index = content.find(quote, index + 1)
    return 1


def run_local_rules(content: str, config: RulesConfig | None = None) -> list[AuditIssue]:
    config = config or load_config()
    issues: list[AuditIssue] = []
    counter = 0

    def add(**kwargs) -> None:
        nonlocal counter
        counter += 1
        issues.append(_make_issue(counter, **kwargs))

    for term in config.sensitive_terms:
        if not term:
            continue
        start = content.find(term)
        while start != -1:
            end = start + len(term)
            add(
                category=IssueCategory.sensitive_term,
                severity=IssueSeverity.critical,
                quote=term,
                occurrence=_occurrence_of(content, term, start),
                start=start,
                end=end,
                reason=f"命中自定义敏感词“{term}”。",
                suggestion="请删除或替换该敏感表达，并人工复核上下文。",
            )
            start = content.find(term, end)

    for expression in config.banned_expressions:
        if not expression.text:
            continue
        start = content.find(expression.text)
        while start != -1:
            end = start + len(expression.text)
            add(
                category=IssueCategory.compliance,
                severity=IssueSeverity.warning,
                quote=expression.text,
                occurrence=_occurrence_of(content, expression.text, start),
                start=start,
                end=end,
                reason=f"命中禁用表达“{expression.text}”，可能涉及绝对化或夸大宣传。",
                suggestion=f"建议删除“{expression.text}”或改为有依据、可验证的表述。",
                replacement=expression.replacement,
            )
            start = content.find(expression.text, end)

    try:
        punct = re.compile(config.repeated_punctuation_pattern)
    except re.error:
        punct = None
    if punct:
        for match in punct.finditer(content):
            quote = match.group(0)
            add(
                category=IssueCategory.grammar,
                severity=IssueSeverity.warning,
                quote=quote,
                occurrence=_occurrence_of(content, quote, match.start()),
                start=match.start(),
                end=match.end(),
                reason="存在连续重复标点。",
                suggestion=f"建议将重复标点简化为单个“{quote[0]}”。",
                replacement=quote[0],
            )

    for privacy in config.privacy_patterns:
        try:
            compiled = re.compile(privacy.pattern)
        except re.error:
            # 非法正则安全跳过；警告中不包含稿件内容
            logger.warning("privacy规则正则非法，已跳过 name=%s", privacy.name)
            continue
        try:
            severity = IssueSeverity(privacy.severity)
        except ValueError:
            severity = IssueSeverity.warning
        for match in compiled.finditer(content):
            quote = match.group(0)
            add(
                category=IssueCategory.privacy,
                severity=severity,
                quote=quote,
                occurrence=_occurrence_of(content, quote, match.start()),
                start=match.start(),
                end=match.end(),
                reason=privacy.reason or "检测到可能的个人信息，请人工确认。",
                suggestion=privacy.suggestion or "请确认是否有必要公开该个人信息。",
            )

    max_len = config.max_paragraph_length
    cursor = 0
    for paragraph in content.split("\n"):
        paragraph_len = len(paragraph.strip())
        if paragraph_len > max_len:
            quote = paragraph.strip()[:20]
            start = content.find(quote, cursor)
            if start != -1:
                add(
                    category=IssueCategory.style,
                    severity=IssueSeverity.info,
                    quote=quote,
                    occurrence=_occurrence_of(content, quote, start),
                    start=start,
                    end=start + len(quote),
                    reason=f"段落过长（约{paragraph_len}字），超过建议的{max_len}字。",
                    suggestion="建议将该段落拆分为多个短段落，提升可读性。",
                )
        cursor += len(paragraph) + 1

    return issues


def describe_rules(config: RulesConfig | None = None) -> str:
    """Human-readable rule summary injected into the audit prompt."""
    config = config or load_config()
    lines: list[str] = []
    if config.sensitive_terms:
        lines.append("敏感词（命中即为高风险）：" + "、".join(config.sensitive_terms))
    if config.banned_expressions:
        lines.append(
            "禁用表达（绝对化/夸大宣传）："
            + "、".join(expression.text for expression in config.banned_expressions)
        )
    lines.append(f"单个段落超过{config.max_paragraph_length}字时，应提示拆分。")
    lines.append("连续重复的标点应提示简化。")
    if config.privacy_patterns:
        lines.append("手机号等个人信息需要检查，并在必要时提示人工确认授权与公开必要性。")
    return "\n".join(lines)
