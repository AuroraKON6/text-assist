"""Deterministic cross-section consistency checks.

Only reports problems that can be quoted back to the source (exactQuote +
global position). Uses deterministic ledgers; never invents positions.
"""
from __future__ import annotations

import re

from app.services.longform.capsule import DocumentContextCapsule

_ROLES = (
    "主任|副主任|书记|副书记|局长|副局长|台长|副台长|社长|副社长|总编|副总编|"
    "主编|副主编|记者|主持人|教授|工程师|经理|副经理|所长|院长|处长|科长"
)
_AFTER_RE = re.compile(r"([\u4e00-\u9fff]{2,4})(" + _ROLES + r")")
_BEFORE_RE = re.compile(r"(" + _ROLES + r")([\u4e00-\u9fff]{2,4})")


def _person_roles(text: str) -> dict[str, list[tuple[str, int, int]]]:
    """name -> [(role, start, end)] covering both 张伟主任 and 副主任张伟 orders."""
    grouped: dict[str, list[tuple[str, int, int]]] = {}
    for match in _AFTER_RE.finditer(text):
        grouped.setdefault(match.group(1), []).append(
            (match.group(2), match.start(), match.end())
        )
    for match in _BEFORE_RE.finditer(text):
        grouped.setdefault(match.group(2), []).append(
            (match.group(1), match.start(), match.end())
        )
    return grouped


def _number_conflicts(text: str) -> list[tuple[str, int, int, str, int, int]]:
    """Same leading keyword + same unit but different value, far apart."""
    pattern = re.compile(
        r"([\u4e00-\u9fff]{2,6})(约|超过|近|逾)?\s*(\d+(?:\.\d+)?)\s*(%|％|万元|亿元|元|人|次|小时|分钟|公里)?"
    )
    seen: dict[tuple[str, str], tuple[str, int, int]] = {}
    conflicts = []
    for match in pattern.finditer(text):
        key = (match.group(1), match.group(4) or "")
        if key in seen:
            prev_full, prev_start, _prev_end = seen[key]
            if prev_full != match.group(0) and abs(match.start() - prev_start) > 50:
                conflicts.append(
                    (match.group(0), match.start(), match.end(),
                     prev_full, prev_start, _prev_end)
                )
        else:
            seen[key] = (match.group(0), match.start(), match.end())
    return conflicts


def check_consistency(text: str, capsule: DocumentContextCapsule) -> list[dict]:
    issues: list[dict] = []

    for name, roles in _person_roles(text).items():
        distinct = {role for role, _, _ in roles}
        if len(distinct) > 1 and len(name) >= 2:
            _role, start, end = roles[-1]
            issues.append(
                {
                    "category": "logic",
                    "subtype": "person_title",
                    "severity": "warning",
                    "exactQuote": text[start:end],
                    "start": start,
                    "end": end,
                    "reason": f"人物“{name}”在全文中出现多种职务：{'、'.join(sorted(distinct))}。",
                    "suggestion": "请核查该人物的准确职务并统一表述。",
                    "reviewRequired": True,
                }
            )

    for current, cs, ce, previous, _ps, _pe in _number_conflicts(text):
        issues.append(
            {
                "category": "logic",
                "subtype": "number_unit",
                "severity": "warning",
                "exactQuote": text[cs:ce],
                "start": cs,
                "end": ce,
                "reason": f"同一口径数字前后不一致：前文“{previous}”，后文“{current}”。",
                "suggestion": "请核对原始来源，统一该数字。",
                "reviewRequired": True,
            }
        )

    return issues
