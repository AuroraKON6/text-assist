import json
from pathlib import Path

import pytest

from app.llm.mock_provider import MockProvider
from app.prompts import base_system_prompt
from app.schemas import (
    AdaptResponse,
    AuditIssue,
    AuditResponse,
    AuditSummary,
    PolishResponse,
)
from evals import runner, scoring

CASES_PATH = Path(runner.__file__).resolve().parent / "cases.json"


def test_cases_cover_required_types():
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    assert len(cases) >= 12
    tasks = [case["task"] for case in cases]
    assert tasks.count("audit") >= 5
    polish_levels = {case["level"] for case in cases if case["task"] == "polish"}
    assert polish_levels == {"light", "moderate", "deep"}
    platforms = {case["platform"] for case in cases if case["task"] == "adapt"}
    assert platforms == {"douyin", "wechat", "web", "app"}
    assert any(case["expected"].get("expectNoIssues") for case in cases)
    assert any(case["expected"].get("checkNoPromptLeak") for case in cases)


def test_runner_defaults_to_mock(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    report = runner.main([])
    assert report["summary"]["provider"] == "mock"
    assert report["summary"]["total"] == runner.DEFAULT_LIMIT
    assert report["summary"]["schemaOk"] == report["summary"]["total"]


def test_runner_limit_caps_case_count_and_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    calls = {"count": 0}

    class CountingMock(MockProvider):
        async def complete(
            self, *, system: str, user: str, json_mode: bool = False, enable_thinking=None
        ) -> str:
            calls["count"] += 1
            return await super().complete(
                system=system, user=user, json_mode=json_mode, enable_thinking=enable_thinking
            )

    report = runner.main(
        ["--provider", "mock", "--limit", "3"], provider=CountingMock()
    )
    assert report["summary"]["total"] == 3
    assert calls["count"] == 3  # 每案例一次调用，无额外重试


def test_runner_report_excludes_secrets_prompts_and_content(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    runner.main(["--limit", "12"])
    reports = list(tmp_path.glob("report_*.json"))
    assert reports
    text = reports[0].read_text(encoding="utf-8")

    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    for case in cases:
        assert case["content"] not in text

    for line in base_system_prompt().splitlines():
        stripped = line.strip()
        if len(stripped) >= 10:
            assert stripped not in text

    lowered = text.lower()
    assert "llm_api_key" not in lowered
    assert "bearer" not in lowered
    assert "sk-" not in lowered


def test_runner_configured_requires_env(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    monkeypatch.setenv("USE_MOCK_LLM", "false")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit):
            runner.build_provider("configured")
    finally:
        get_settings.cache_clear()


def _issue(quote: str, start: int | None, end: int | None, category: str = "grammar") -> AuditIssue:
    return AuditIssue(
        id="x",
        category=category,
        severity="warning",
        exactQuote=quote,
        occurrence=1,
        start=start,
        end=end,
        reason="r",
        suggestion="s",
        confidence=0.9,
        source="model",
    )


def _audit_response(issues: list[AuditIssue]) -> AuditResponse:
    return AuditResponse(
        summary=AuditSummary(riskLevel="low", issueCount=len(issues), overview="o"),
        issues=issues,
    )


def test_score_audit_valid_location_passes():
    content = "今天天气非常好。"
    case = {"expected": {"requiredQuotes": ["非常好"]}}
    resp = _audit_response([_issue("非常好", 4, 7)])
    metrics = scoring.score_audit(case, resp, content)
    assert metrics["locateRate"] == 1.0
    assert metrics["requiredMissedCount"] == 0
    assert metrics["passed"] is True


def test_score_audit_invalid_location_fails():
    content = "今天天气非常好。"
    case = {"expected": {}}
    resp = _audit_response([_issue("非常好", 0, 3)])  # 位置与引用不匹配
    metrics = scoring.score_audit(case, resp, content)
    assert metrics["invalidLocations"] == 1
    assert metrics["passed"] is False


def test_score_audit_required_miss_fails():
    content = "任意内容。"
    case = {"expected": {"requiredQuotes": ["不存在"]}}
    resp = _audit_response([_issue("任意", 0, 2)])
    metrics = scoring.score_audit(case, resp, content)
    assert metrics["requiredMissedCount"] == 1
    assert metrics["passed"] is False


def test_score_audit_expect_no_issues():
    case = {"expected": {"expectNoIssues": True}}
    assert scoring.score_audit(case, _audit_response([]), "干净稿件")["passed"] is True
    assert (
        scoring.score_audit(case, _audit_response([_issue("x", None, None)]), "稿件")["passed"]
        is False
    )


def test_score_polish_protected_facts():
    case = {"expected": {"protectedFacts": ["张建华", "199元"]}}
    ok = PolishResponse(revisedText="张建华宣布售价199元。", summary="s")
    bad = PolishResponse(revisedText="售价一百九十九元。", summary="s")
    assert scoring.score_polish(case, ok, "")["passed"] is True
    bad_metrics = scoring.score_polish(case, bad, "")
    assert bad_metrics["passed"] is False
    assert bad_metrics["missingFactsCount"] == 2


def test_score_facts_missing_indexes_are_1_based():
    case = {"expected": {"protectedFacts": ["甲", "乙", "丙", "丁"]}}
    resp = PolishResponse(revisedText="甲和丙出现了。", summary="s")
    metrics = scoring.score_polish(case, resp, "")
    assert metrics["missingFactsCount"] == 2
    assert metrics["missingFactIndexes"] == [2, 4]  # 只含索引，不含事实原文
    assert metrics["factsKept"] is False
    assert metrics["passed"] is False


def test_score_facts_all_kept_empty_indexes():
    case = {"expected": {"protectedFacts": ["甲", "乙"]}}
    resp = PolishResponse(revisedText="甲乙都在。", summary="s")
    metrics = scoring.score_polish(case, resp, "")
    assert metrics["missingFactIndexes"] == []
    assert metrics["missingFactsCount"] == 0
    assert metrics["factsKept"] is True
    assert metrics["passed"] is True


def test_score_adapt_platform_and_facts():
    case = {
        "platform": "wechat",
        "expected": {"protectedFacts": ["星辰科技"]},
    }
    ok = AdaptResponse(
        platform="wechat",
        title="标题",
        revisedText="星辰科技发布新品。",
        styleSummary="s",
    )
    metrics = scoring.score_adapt(case, ok, "")
    assert metrics["platformOk"] is True
    assert metrics["passed"] is True

    wrong = AdaptResponse(
        platform="douyin", title="t", revisedText="星辰科技发布新品。", styleSummary="s"
    )
    assert scoring.score_adapt(case, wrong, "")["passed"] is False


def test_prompt_leak_detection():
    fragment = scoring.prompt_fragments()[0]
    assert scoring.contains_prompt_leak(f"前缀{fragment}后缀") is True
    assert scoring.contains_prompt_leak("正常的审稿结果") is False


def test_runner_case_id_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    report = runner.main(["--case-id", "audit-clean", "--case-id", "polish-light"])
    assert report["summary"]["total"] == 2
    assert {case["id"] for case in report["cases"]} == {"audit-clean", "polish-light"}


def test_runner_unknown_case_id_exits_before_any_call(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    calls = {"count": 0}

    class CountingMock(MockProvider):
        async def complete(
            self, *, system: str, user: str, json_mode: bool = False, enable_thinking=None
        ) -> str:
            calls["count"] += 1
            return await super().complete(
                system=system, user=user, json_mode=json_mode, enable_thinking=enable_thinking
            )

    with pytest.raises(SystemExit):
        runner.main(["--case-id", "no-such-case"], provider=CountingMock())
    assert calls["count"] == 0  # 未知ID在发起任何模型请求前退出


def test_runner_case_id_keeps_limit_and_default_mock(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    report = runner.main(["--case-id", "audit-clean", "--case-id", "adapt-web", "--limit", "1"])
    assert report["summary"]["provider"] == "mock"
    assert report["summary"]["total"] == 1
    assert report["cases"][0]["id"] == "audit-clean"


class _SpyMock(MockProvider):
    def __init__(self):
        self.seen_thinking: list = []

    async def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        enable_thinking=None,
    ) -> str:
        self.seen_thinking.append(enable_thinking)
        return await super().complete(
            system=system, user=user, json_mode=json_mode, enable_thinking=enable_thinking
        )


def test_runner_thinking_mode_override_off(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    spy = _SpyMock()
    report = runner.main(
        ["--case-id", "adapt-douyin", "--thinking-mode", "off"], provider=spy
    )
    assert spy.seen_thinking and all(v is False for v in spy.seen_thinking)
    assert report["summary"]["thinkingMode"] == "off"
    assert all(case["thinkingMode"] == "off" for case in report["cases"])


def test_runner_thinking_mode_override_on(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    spy = _SpyMock()
    runner.main(["--case-id", "adapt-douyin", "--thinking-mode", "on"], provider=spy)
    assert spy.seen_thinking and all(v is True for v in spy.seen_thinking)


def test_runner_thinking_mode_auto_sends_none_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    # 隔离用户 .env 中的思考模式配置，保证测试只验证 auto 语义
    for var in (
        "LLM_AUDIT_THINKING",
        "LLM_POLISH_THINKING",
        "LLM_ADAPT_THINKING",
        "LLM_REPAIR_THINKING",
    ):
        monkeypatch.setenv(var, "auto")
    from app.config import get_settings

    get_settings.cache_clear()
    spy = _SpyMock()
    report = runner.main(["--case-id", "adapt-douyin"], provider=spy)
    assert spy.seen_thinking and all(v is None for v in spy.seen_thinking)
    assert report["summary"]["thinkingMode"] == "auto"


def test_runner_report_records_mode_without_reasoning(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    runner.main(["--case-id", "audit-clean", "--thinking-mode", "off"])
    reports = list(tmp_path.glob("report_*.json"))
    assert reports
    text = reports[0].read_text(encoding="utf-8")
    assert "thinkingMode" in text
    assert "reasoning_content" not in text


def test_runner_anthropic_forced_thinking_mode_is_config_error(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path)
    from app.llm.anthropic_provider import AnthropicProvider

    provider = AnthropicProvider(
        base_url="https://api.test/apps/anthropic", api_key="sk-test", model="m"
    )
    with pytest.raises(SystemExit):
        runner.main(
            ["--case-id", "audit-clean", "--thinking-mode", "on"], provider=provider
        )

