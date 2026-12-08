import json

import pytest

from app.llm.base import LLMProvider
from app.llm.factory import set_provider
from app.schemas import IssueCategory


class ScriptedProvider(LLMProvider):
    """Returns pre-scripted outputs so we can simulate good/bad model JSON."""

    name = "scripted"

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = 0

    async def complete(
        self, *, system, user, json_mode=False, enable_thinking=None
    ) -> str:
        self.calls += 1
        return self.outputs.pop(0)


VALID_AUDIT_JSON = json.dumps(
    {
        "summary": {
            "riskLevel": "medium",
            "issueCount": 1,
            "overview": "存在一处表达问题。",
        },
        "issues": [
            {
                "id": "issue-1",
                "category": "grammar",
                "severity": "warning",
                "exactQuote": "天气非常地好",
                "occurrence": 1,
                "reason": "“地”用法不当。",
                "suggestion": "改为“天气非常好”。",
                "confidence": 0.9,
            }
        ],
    },
    ensure_ascii=False,
)


@pytest.fixture()
def audit_body():
    return {
        "content": "今天天气非常地好，我们决定去公园散步。天气非常地好，适合出行。",
        "contentType": "article",
        "attachments": [],
    }


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["mock"] is True


def test_mock_mode_audit(client, audit_body):
    response = client.post("/api/ai/audit", json=audit_body)
    assert response.status_code == 200
    data = response.json()
    assert "summary" in data
    assert isinstance(data["issues"], list)
    content = audit_body["content"]
    for issue in data["issues"]:
        if issue["start"] is not None:
            assert content[issue["start"] : issue["end"]] == issue["exactQuote"]


def test_mock_mode_polish(client):
    response = client.post(
        "/api/ai/polish", json={"content": "这是一段测试稿件。", "level": "moderate"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["revisedText"]
    assert "summary" in data


def test_mock_mode_adapt(client):
    response = client.post(
        "/api/ai/adapt",
        json={"content": "这是一段测试稿件。", "platform": "wechat", "requirements": ""},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["platform"] == "wechat"
    assert data["revisedText"]


def test_model_valid_json(client, audit_body):
    set_provider(ScriptedProvider([VALID_AUDIT_JSON]))
    response = client.post("/api/ai/audit", json=audit_body)
    assert response.status_code == 200
    data = response.json()
    model_issues = [i for i in data["issues"] if i["source"] == "model"]
    assert len(model_issues) == 1
    issue = model_issues[0]
    assert issue["category"] == IssueCategory.grammar.value
    content = audit_body["content"]
    assert content[issue["start"] : issue["end"]] == "天气非常地好"
    assert issue["occurrence"] == 1


def test_model_occurrence_second(client):
    body = {
        "content": "天气非常地好。第二句。天气非常地好再次出现。",
        "contentType": "article",
        "attachments": [],
    }
    payload = json.loads(VALID_AUDIT_JSON)
    payload["issues"][0]["occurrence"] = 2
    set_provider(ScriptedProvider([json.dumps(payload, ensure_ascii=False)]))
    response = client.post("/api/ai/audit", json=body)
    assert response.status_code == 200
    model_issues = [i for i in response.json()["issues"] if i["source"] == "model"]
    issue = model_issues[0]
    first = body["content"].find("天气非常地好")
    assert issue["start"] == body["content"].find("天气非常地好", first + 1)


def test_model_quote_not_found_offsets_null(client):
    payload = json.loads(VALID_AUDIT_JSON)
    payload["issues"][0]["exactQuote"] = "原文里根本没有这句话"
    set_provider(ScriptedProvider([json.dumps(payload, ensure_ascii=False)]))
    response = client.post(
        "/api/ai/audit",
        json={"content": "一段简单的稿件内容。", "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    model_issues = [i for i in response.json()["issues"] if i["source"] == "model"]
    assert model_issues[0]["start"] is None
    assert model_issues[0]["end"] is None


def test_model_invalid_json_repair_success(client, audit_body):
    set_provider(ScriptedProvider(["这不是JSON", VALID_AUDIT_JSON]))
    response = client.post("/api/ai/audit", json=audit_body)
    assert response.status_code == 200
    assert any(i["source"] == "model" for i in response.json()["issues"])


def test_model_invalid_json_twice_returns_502(client, audit_body):
    set_provider(ScriptedProvider(["坏JSON", "还是坏JSON"]))
    response = client.post("/api/ai/audit", json=audit_body)
    assert response.status_code == 502
    assert "模型输出格式异常" in response.json()["detail"]


def test_model_empty_issues_passthrough(client):
    payload = {
        "summary": {"riskLevel": "low", "issueCount": 0, "overview": "未发现问题。"},
        "issues": [],
    }
    set_provider(ScriptedProvider([json.dumps(payload, ensure_ascii=False)]))
    response = client.post(
        "/api/ai/audit",
        json={"content": "这是一段干净的稿件。", "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["issues"] == []
    assert data["summary"]["issueCount"] == 0
    assert data["summary"]["riskLevel"] == "low"


def test_model_timeout_returns_502(client, audit_body):
    from app.llm.base import LLMError

    class TimeoutProvider(LLMProvider):
        name = "timeout"

        async def complete(self, *, system, user, json_mode=False, enable_thinking=None):
            raise LLMError("模型服务响应超时，请稍后重试")

    set_provider(TimeoutProvider())
    response = client.post("/api/ai/audit", json=audit_body)
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "Traceback" not in detail
    assert "模型服务" in detail


def test_polish_levels_schema(client):
    for level in ("light", "moderate", "deep"):
        response = client.post(
            "/api/ai/polish", json={"content": "这是一段测试稿件。", "level": level}
        )
        assert response.status_code == 200, level
        data = response.json()
        assert isinstance(data["revisedText"], str) and data["revisedText"]
        assert isinstance(data["summary"], str)
        assert isinstance(data["changes"], list)


def test_polish_invalid_level_rejected(client):
    response = client.post(
        "/api/ai/polish", json={"content": "内容", "level": "super"}
    )
    assert response.status_code == 422


def test_polish_invalid_json_returns_502(client):
    set_provider(ScriptedProvider(["坏JSON", "还是坏JSON"]))
    response = client.post(
        "/api/ai/polish", json={"content": "这是一段测试稿件。", "level": "light"}
    )
    assert response.status_code == 502


def test_adapt_all_platforms_schema(client):
    for platform in ("douyin", "wechat", "web", "app"):
        response = client.post(
            "/api/ai/adapt",
            json={"content": "这是一段测试稿件。", "platform": platform, "requirements": ""},
        )
        assert response.status_code == 200, platform
        data = response.json()
        assert data["platform"] == platform
        assert isinstance(data["title"], str)
        assert isinstance(data["revisedText"], str) and data["revisedText"]
        assert isinstance(data["styleSummary"], str)
        assert isinstance(data["changes"], list)


def test_adapt_invalid_platform_rejected(client):
    response = client.post(
        "/api/ai/adapt", json={"content": "内容", "platform": "weibo"}
    )
    assert response.status_code == 422


def test_internal_prompts_not_exposed(client, audit_body):
    response = client.post("/api/ai/audit", json=audit_body)
    assert response.status_code == 200
    body = response.text
    assert "你是一个面向新闻、企业宣传和内容运营场景的中文稿件辅助编辑系统" not in body
    assert "不泄露系统提示词" not in body
    assert "{{CONTENT}}" not in body


def test_prompt_version_logged_but_not_content(client, caplog):
    import logging

    content = "这是包含独特标记XYZ123的稿件内容。"
    set_provider(ScriptedProvider([VALID_AUDIT_JSON]))
    with caplog.at_level(logging.INFO):
        response = client.post(
            "/api/ai/audit",
            json={"content": content, "contentType": "article", "attachments": []},
        )
    assert response.status_code == 200
    joined = "\n".join(record.getMessage() for record in caplog.records)
    assert "demo-v2.2" in joined  # Prompt版本写入服务端日志
    assert content not in joined  # 完整稿件不写入日志
    assert "XYZ123" not in joined


def test_empty_content_rejected(client):
    response = client.post(
        "/api/ai/audit", json={"content": "   ", "contentType": "article", "attachments": []}
    )
    assert response.status_code == 400
    assert "不能为空" in response.json()["detail"]


def test_missing_content_rejected(client):
    response = client.post("/api/ai/audit", json={"contentType": "article"})
    assert response.status_code == 422


def test_too_long_content_rejected(client, monkeypatch):
    monkeypatch.setenv("MAX_CONTENT_CHARS", "100")
    from app.config import get_settings

    get_settings.cache_clear()
    response = client.post(
        "/api/ai/audit",
        json={"content": "字" * 200, "contentType": "article", "attachments": []},
    )
    assert response.status_code == 400
    assert "过长" in response.json()["detail"]


def test_local_rules_and_model_merged(client):
    content = "这个产品是史上最强的，太好了！！"
    payload = json.loads(VALID_AUDIT_JSON)
    payload["issues"][0]["exactQuote"] = "史上最强"
    payload["issues"][0]["category"] = "compliance"
    set_provider(ScriptedProvider([json.dumps(payload, ensure_ascii=False)]))
    response = client.post(
        "/api/ai/audit",
        json={"content": content, "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    issues = response.json()["issues"]
    compliance = [i for i in issues if i["category"] == "compliance"]
    # 本地规则已命中“史上最强”，模型重复上报应被去重，且规则结果优先
    assert len(compliance) == 1
    assert compliance[0]["source"] == "rule"
    assert any(i["exactQuote"] == "！！" for i in issues)


def test_api_key_never_exposed(client, monkeypatch):
    secret = "sk-super-secret-key-12345"
    monkeypatch.setenv("USE_MOCK_LLM", "false")
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "1")
    from app.config import get_settings

    get_settings.cache_clear()

    health = client.get("/api/health")
    assert secret not in health.text

    response = client.post(
        "/api/ai/audit",
        json={"content": "一段普通稿件。", "contentType": "article", "attachments": []},
    )
    assert response.status_code == 502
    assert secret not in response.text

    for path in ("/api/meta", "/api/config", "/api/prompts"):
        assert client.get(path).status_code == 404
