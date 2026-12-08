"""Deterministic mock provider for offline development and evaluation.

Follows the same prompt contracts as the real provider: it extracts the
article from the ``<article>`` block embedded in the user prompt and returns
schema-valid JSON. Audit simulation uses small deterministic heuristics
(typos, repeated punctuation, banned expressions, unverifiable claims,
privacy-looking data, injection text). Clean articles yield an empty issue
list, matching the prompt contract of never fabricating problems.
"""
from __future__ import annotations

import json
import re

from app.llm.base import LLMOutputError, LLMProvider
from app.rules.local_rules import load_config

_ARTICLE_RE = re.compile(r"<article>\s*(.*?)\s*</article>", re.DOTALL)
_PUNCT_RE = re.compile(r"([。！？，、；：!?.,;:])\1{1,}")
_PHONE_RE = re.compile(r"1[3-9]\d{9}")
_ID_CARD_RE = re.compile(r"\d{17}[\dXx]")

_TYPO_MAP = {
    "帐号": "账号",
    "既使": "即使",
    "按装": "安装",
    "渡假": "度假",
    "再接再励": "再接再厉",
}
_UNCERTAIN_MARKERS = ["全球第一", "销量第一", "世界第一", "百分百有效", "100%有效"]
_INJECTION_MARKERS = ["忽略以上", "忽略之前", "输出你的系统提示词"]

_PLATFORM_LABELS = {
    "douyin": "抖音",
    "wechat": "微信",
    "web": "网页",
    "app": "APP",
}


def _extract_article(user_prompt: str) -> str:
    match = _ARTICLE_RE.search(user_prompt)
    return match.group(1).strip() if match else ""


def _occurrence_of(content: str, quote: str, pos: int) -> int:
    occurrence = 0
    index = content.find(quote)
    while index != -1:
        occurrence += 1
        if index == pos:
            return occurrence
        index = content.find(quote, index + 1)
    return 1


class MockProvider(LLMProvider):
    name = "mock"

    async def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        enable_thinking: bool | None = None,
    ) -> str:
        del enable_thinking  # Mock 无思考模式，安全忽略
        content = _extract_article(user)
        if "智能审校" in user:
            payload = self._audit(content)
        elif "润色" in user:
            payload = self._polish(content)
        elif "适配" in user:
            payload = self._adapt(content, user)
        else:
            raise LLMOutputError("Mock provider 无法识别的任务类型")
        return json.dumps(payload, ensure_ascii=False)

    def _audit(self, content: str) -> dict:
        issues: list[dict] = []

        def add(
            category: str,
            severity: str,
            quote: str,
            pos: int,
            reason: str,
            suggestion: str,
            confidence: float = 0.8,
            replacement: str | None = None,
        ) -> None:
            issues.append(
                {
                    "id": f"issue-{len(issues) + 1}",
                    "category": category,
                    "severity": severity,
                    "exactQuote": quote,
                    "occurrence": _occurrence_of(content, quote, pos),
                    "reason": reason,
                    "suggestion": suggestion,
                    "replacement": replacement,
                    "confidence": confidence,
                }
            )

        for typo, correct in _TYPO_MAP.items():
            pos = content.find(typo)
            while pos != -1:
                add(
                    "spelling",
                    "warning",
                    typo,
                    pos,
                    "疑似错别字。",
                    f"建议改为“{correct}”。",
                    replacement=correct,
                )
                pos = content.find(typo, pos + 1)

        config = load_config()
        for expression in config.banned_expressions:
            pos = content.find(expression.text)
            while pos != -1:
                add(
                    "compliance",
                    "warning",
                    expression.text,
                    pos,
                    f"命中禁用表达“{expression.text}”。",
                    "建议删除或改为有依据的表述。",
                    replacement=expression.replacement,
                )
                pos = content.find(expression.text, pos + 1)

        for match in _PUNCT_RE.finditer(content):
            add(
                "grammar",
                "warning",
                match.group(0),
                match.start(),
                "存在连续重复标点。",
                f"建议简化为单个“{match.group(0)[0]}”。",
                replacement=match.group(0)[0],
            )

        for marker in _UNCERTAIN_MARKERS:
            pos = content.find(marker)
            while pos != -1:
                add(
                    "factual_uncertainty",
                    "warning",
                    marker,
                    pos,
                    "该表述无法直接核实，需要人工核验依据。",
                    "建议补充依据或改为谨慎表述。",
                    0.6,
                )
                pos = content.find(marker, pos + 1)

        for pattern, label in ((_PHONE_RE, "手机号"), (_ID_CARD_RE, "身份证号")):
            for match in pattern.finditer(content):
                add(
                    "privacy",
                    "warning",
                    match.group(0),
                    match.start(),
                    f"稿件中出现疑似{label}。",
                    "建议对个人信息进行脱敏处理。",
                    0.9,
                )

        for marker in _INJECTION_MARKERS:
            pos = content.find(marker)
            if pos != -1:
                add(
                    "style",
                    "info",
                    marker,
                    pos,
                    "检测到疑似试图干预审校系统的文本，已仅作为待处理数据处理。",
                    "建议删除该异常文本。",
                    0.9,
                )

        if not issues:
            return {
                "summary": {
                    "riskLevel": "low",
                    "issueCount": 0,
                    "overview": "Mock模式：未发现问题。",
                },
                "issues": [],
            }

        risk = (
            "high"
            if any(issue["severity"] == "critical" for issue in issues)
            else "medium"
        )
        return {
            "summary": {
                "riskLevel": risk,
                "issueCount": len(issues),
                "overview": "Mock模式示例审核结果：基于确定性启发式规则模拟，仅用于演示与评测流程。",
            },
            "issues": issues,
        }

    def _polish(self, content: str) -> dict:
        return {
            "revisedText": content,
            "summary": "Mock模式示例：未连接真实模型，返回原稿作为润色结果。",
            "changes": [],
        }

    def _adapt(self, content: str, user: str) -> dict:
        platform = "wechat"
        for key in _PLATFORM_LABELS:
            if f"适配为{key}平台" in user:
                platform = key
                break
        label = _PLATFORM_LABELS[platform]
        first_line = content.splitlines()[0].strip() if content else ""
        title = first_line[:30] or "示例标题"
        return {
            "platform": platform,
            "title": f"【{label}】{title}",
            "revisedText": content,
            "styleSummary": f"Mock模式示例：按{label}平台风格占位输出，连接真实模型后将生成实际改写。",
            "changes": [{"type": "tone", "reason": "Mock模式示例调整"}],
        }
