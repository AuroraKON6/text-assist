import json

from app.llm.base import LLMProvider
from app.llm.factory import set_provider
from app.rules.local_rules import (
    BannedExpression,
    load_config,
    run_local_rules,
)
from app.schemas import IssueCategory

CONTENT = "该产品是史上最强的保温产品。现场气氛热烈！！结束。"


def _issues(content=CONTENT):
    return run_local_rules(content)


def test_banned_expression_replacement_configured():
    banned = [i for i in _issues() if i.category == IssueCategory.compliance]
    assert len(banned) == 1
    issue = banned[0]
    assert issue.exactQuote == "史上最强"
    assert issue.replacement == "具有竞争力"
    # suggestion 仍是给编辑看的说明，与 replacement 不同
    assert "建议" in issue.suggestion
    assert issue.suggestion != issue.replacement


def test_banned_replacement_produces_natural_sentence():
    original = "该产品是史上最强的保温产品。"
    issue = next(
        i for i in run_local_rules(original) if i.category == IssueCategory.compliance
    )
    fixed = (
        original[: issue.start] + issue.replacement + original[issue.end :]
    )
    assert fixed == "该产品是具有竞争力的保温产品。"


def test_repeated_punctuation_replacement_single():
    punct = [i for i in _issues() if i.category == IssueCategory.grammar]
    assert len(punct) == 1
    issue = punct[0]
    assert issue.exactQuote == "！！"
    assert issue.replacement == "！"
    fixed = CONTENT[: issue.start] + issue.replacement + CONTENT[issue.end :]
    assert "！" in fixed and "！！" not in fixed


def test_privacy_replacement_is_null():
    content = "请联系13800138000。"
    privacy = [i for i in run_local_rules(content) if i.category == IssueCategory.privacy]
    assert len(privacy) == 1
    assert privacy[0].replacement is None


def test_sensitive_term_replacement_is_null():
    content = "包含示例敏感词A的稿件。"
    sensitive = [
        i for i in run_local_rules(content) if i.category == IssueCategory.sensitive_term
    ]
    assert len(sensitive) == 1
    assert sensitive[0].replacement is None


def test_long_paragraph_replacement_is_null():
    content = "字" * 400
    style = [i for i in run_local_rules(content) if i.category == IssueCategory.style]
    assert len(style) == 1
    assert style[0].replacement is None


def test_old_string_banned_config_compat_null(tmp_path):
    config_file = tmp_path / "rules.json"
    config_file.write_text(
        json.dumps(
            {
                "sensitive_terms": [],
                "banned_expressions": ["旧格式表达"],
                "max_paragraph_length": 10000,
            }
        ),
        encoding="utf-8",
    )
    config = load_config(config_file)
    assert config.banned_expressions == [BannedExpression(text="旧格式表达")]
    issues = run_local_rules("这是旧格式表达。", config)
    assert issues[0].replacement is None


def test_object_banned_config_with_empty_string_replacement(tmp_path):
    config_file = tmp_path / "rules.json"
    config_file.write_text(
        json.dumps(
            {
                "banned_expressions": [{"text": "冗余短语", "replacement": ""}],
                "max_paragraph_length": 10000,
            }
        ),
        encoding="utf-8",
    )
    config = load_config(config_file)
    issues = run_local_rules("保留前后，冗余短语删除。", config)
    # 空字符串表示“删除”，必须与 null 区分
    assert issues[0].replacement == ""


def test_api_schema_includes_replacement():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    response = client.post(
        "/api/ai/audit",
        json={"content": CONTENT, "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    issues = response.json()["issues"]
    assert issues and all("replacement" in issue for issue in issues)
    compliance = [i for i in issues if i["category"] == "compliance"]
    assert compliance[0]["replacement"] == "具有竞争力"


def test_model_missing_replacement_defaults_null():
    class NoReplacementProvider(LLMProvider):
        name = "no-replacement"

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            return json.dumps(
                {
                    "summary": {"riskLevel": "low", "issueCount": 1, "overview": "o"},
                    "issues": [
                        {
                            "category": "grammar",
                            "severity": "warning",
                            "exactQuote": "气温",
                            "occurrence": 1,
                            "reason": "r",
                            "suggestion": "s",
                            "confidence": 0.8,
                        }
                    ],
                },
                ensure_ascii=False,
            )

    set_provider(NoReplacementProvider())
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    response = client.post(
        "/api/ai/audit",
        json={"content": "今天气温很好。", "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    model_issues = [i for i in response.json()["issues"] if i["source"] == "model"]
    assert model_issues[0]["replacement"] is None
