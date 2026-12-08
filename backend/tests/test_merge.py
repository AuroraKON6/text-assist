from app.schemas import AuditIssue, IssueCategory, IssueSeverity
from app.services.audit_service import merge_issues


def _issue(category, quote, occurrence=1, source="model", severity=IssueSeverity.warning):
    return AuditIssue(
        id="x",
        category=category,
        severity=severity,
        exactQuote=quote,
        occurrence=occurrence,
        start=0,
        end=len(quote),
        reason="r",
        suggestion="s",
        confidence=0.9,
        source=source,
    )


def test_merge_dedupes_same_problem():
    rule = [_issue(IssueCategory.sensitive_term, "敏感词", source="rule", severity=IssueSeverity.critical)]
    model = [_issue(IssueCategory.sensitive_term, "敏感词", source="model")]
    merged = merge_issues(rule, model)
    assert len(merged) == 1
    assert merged[0].source == "rule"


def test_merge_keeps_distinct_problems():
    rule = [_issue(IssueCategory.grammar, "！！", source="rule")]
    model = [
        _issue(IssueCategory.logic, "前后矛盾的句子"),
        _issue(IssueCategory.grammar, "另一个问题"),
    ]
    merged = merge_issues(rule, model)
    assert len(merged) == 3


def test_merge_same_quote_different_occurrence_kept():
    model = [
        _issue(IssueCategory.spelling, "重复词", occurrence=1),
        _issue(IssueCategory.spelling, "重复词", occurrence=2),
    ]
    merged = merge_issues([], model)
    assert len(merged) == 2
