import logging

from app.rules.local_rules import (
    PrivacyPattern,
    RulesConfig,
    describe_rules,
    run_local_rules,
)
from app.schemas import AuditIssue, IssueCategory, IssueSeverity
from app.services.audit_service import merge_issues

PHONE = "13800138000"
PHONE2 = "15912345678"


def _config_with(patterns) -> RulesConfig:
    return RulesConfig(
        sensitive_terms=[],
        banned_expressions=[],
        max_paragraph_length=10000,
        privacy_patterns=patterns,
    )


def _phone_pattern(**overrides) -> PrivacyPattern:
    base = {
        "name": "mainland_mobile_phone",
        "pattern": r"(?<!\d)1[3-9]\d{9}(?!\d)",
        "severity": "warning",
        "reason": "检测到可能的个人手机号码。",
        "suggestion": "请脱敏处理。",
    }
    base.update(overrides)
    return PrivacyPattern(**base)


def _privacy_issues(content, patterns=None):
    config = _config_with(patterns if patterns is not None else [_phone_pattern()])
    return [
        issue
        for issue in run_local_rules(content, config)
        if issue.category == IssueCategory.privacy
    ]


def test_single_phone_hits_privacy():
    issues = _privacy_issues(f"联系电话是{PHONE}。")
    assert len(issues) == 1
    issue = issues[0]
    assert issue.category == IssueCategory.privacy
    assert issue.source == "rule"
    assert issue.confidence == 1.0
    assert issue.severity == IssueSeverity.warning


def test_exact_quote_is_full_phone_number():
    content = f"电话{PHONE}结束"
    issue = _privacy_issues(content)[0]
    assert issue.exactQuote == PHONE


def test_start_end_correct():
    content = f"电话{PHONE}结束"
    issue = _privacy_issues(content)[0]
    assert issue.start == content.find(PHONE)
    assert content[issue.start : issue.end] == PHONE


def test_same_phone_twice_occurrence_correct():
    content = f"{PHONE}第一次，后面又出现{PHONE}。"
    issues = sorted(_privacy_issues(content), key=lambda i: i.start)
    assert len(issues) == 2
    assert issues[0].occurrence == 1
    assert issues[1].occurrence == 2
    assert issues[1].start == content.find(PHONE, content.find(PHONE) + 1)


def test_two_different_phones_each_reported():
    content = f"甲{PHONE}，乙{PHONE2}。"
    issues = _privacy_issues(content)
    assert len(issues) == 2
    assert {issue.exactQuote for issue in issues} == {PHONE, PHONE2}


def test_phone_embedded_in_longer_digits_not_matched():
    content = "订单号2013800138000123，另一个138001380001也不是手机号。"
    assert _privacy_issues(content) == []


def test_normal_numbers_dates_prices_not_matched():
    content = "售价199元，2024年5月10日发布，保温12小时，到场300人，第138页，电话400123456。"
    assert _privacy_issues(content) == []


def test_invalid_privacy_regex_safely_skipped(caplog):
    patterns = [_phone_pattern(name="bad-regex", pattern="("), _phone_pattern()]
    with caplog.at_level(logging.WARNING):
        issues = _privacy_issues(f"号码{PHONE}", patterns)
    assert len(issues) == 1  # 非法正则被跳过，合法规则仍生效
    assert any("bad-regex" in record.getMessage() for record in caplog.records)


def test_privacy_rule_and_model_result_deduped():
    content = f"请联系{PHONE}。"
    rule_issues = _privacy_issues(content)
    model_issue = AuditIssue(
        id="m1",
        category=IssueCategory.privacy,
        severity=IssueSeverity.warning,
        exactQuote=PHONE,
        occurrence=1,
        start=content.find(PHONE),
        end=content.find(PHONE) + len(PHONE),
        reason="模型发现",
        suggestion="模型建议",
        confidence=0.8,
        source="model",
    )
    merged = merge_issues(rule_issues, [model_issue])
    privacy = [issue for issue in merged if issue.category == IssueCategory.privacy]
    assert len(privacy) == 1
    assert privacy[0].source == "rule"


def test_describe_rules_mentions_privacy_without_full_regex():
    config = _config_with([_phone_pattern()])
    text = describe_rules(config)
    assert "手机号等个人信息" in text
    assert "1[3-9]" not in text
    assert "(?<!\\d)" not in text


def test_logs_do_not_contain_matched_phone(caplog):
    with caplog.at_level(logging.DEBUG):
        _privacy_issues(f"电话号码{PHONE}。")
    joined = "\n".join(record.getMessage() for record in caplog.records)
    assert PHONE not in joined
