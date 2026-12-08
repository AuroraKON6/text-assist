from app.rules.local_rules import BannedExpression, RulesConfig, run_local_rules
from app.schemas import IssueCategory, IssueSeverity


def _config(**overrides) -> RulesConfig:
    base = {
        "sensitive_terms": ["示例敏感词A"],
        "banned_expressions": [BannedExpression(text="史上最强")],
        "max_paragraph_length": 50,
        "repeated_punctuation_pattern": r"([。！？，、；：!?.,;:])\1{1,}",
    }
    base.update(overrides)
    return RulesConfig(**base)


def test_sensitive_term_critical():
    issues = run_local_rules("这里包含示例敏感词A，需要处理。", _config())
    sensitive = [i for i in issues if i.category == IssueCategory.sensitive_term]
    assert len(sensitive) == 1
    issue = sensitive[0]
    assert issue.severity == IssueSeverity.critical
    assert issue.source == "rule"
    assert issue.exactQuote == "示例敏感词A"
    assert issue.start is not None and issue.end is not None


def test_banned_expression_warning():
    issues = run_local_rules("这是史上最强的产品。", _config())
    banned = [i for i in issues if i.category == IssueCategory.compliance]
    assert len(banned) == 1
    assert banned[0].severity == IssueSeverity.warning
    assert banned[0].exactQuote == "史上最强"


def test_repeated_punctuation():
    content = "太好了！！我们成功了。"
    issues = run_local_rules(content, _config())
    punct = [i for i in issues if i.exactQuote == "！！"]
    assert len(punct) == 1
    issue = punct[0]
    assert content[issue.start : issue.end] == "！！"
    assert issue.category == IssueCategory.grammar


def test_long_paragraph_info():
    paragraph = "字" * 80
    issues = run_local_rules(paragraph, _config())
    style = [i for i in issues if i.category == IssueCategory.style]
    assert len(style) == 1
    assert style[0].severity == IssueSeverity.info


def test_multiple_occurrences_counted():
    content = "示例敏感词A出现了，示例敏感词A又出现了。"
    issues = run_local_rules(content, _config())
    sensitive = sorted(
        (i for i in issues if i.category == IssueCategory.sensitive_term),
        key=lambda i: i.start,
    )
    assert len(sensitive) == 2
    assert sensitive[0].occurrence == 1
    assert sensitive[1].occurrence == 2
    for issue in sensitive:
        assert content[issue.start : issue.end] == "示例敏感词A"


def test_clean_content_no_rule_issues():
    assert run_local_rules("这是一段干净的文本。", _config()) == []
