"""DocumentContextCapsule: structured, verifiable full-document context.

Hard state (facts / entities / quotes / terminology) is extracted with
deterministic programs and always carries original positions, so every ledger
entry can be traced back to the source. The original text remains the single
source of truth; model output may supplement style/structure but never
overrides the deterministic ledgers.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

_DATE_RE = re.compile(
    r"(20\d{2}|19\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"
    r"|\d{4}[-/]\d{1,2}[-/]\d{1,2}"
)
_NUMBER_RE = re.compile(
    r"(约|超过|近|逾)?\s*\d+(?:\.\d+)?\s*(%|％|万元|亿元|元|人|次|小时|分钟|公里|米|亩|平方米)?"
)
_QUOTE_RE = re.compile(r"[“\"]([^”\"]{1,200})[”\"]")
_PERSON_HINT_RE = re.compile(r"([\u4e00-\u9fff]{2,4})(?:主任|书记|局长|台长|社长|总编|主编|记者|主持人|教授|工程师|经理|所长|院长)")
_ORG_HINT_RE = re.compile(r"([\u4e00-\u9fff]{2,12}(?:台|电视台|融媒体中心|报社|通讯社|集团|公司|委员会|办公室|宣传部|频道|栏目))")


@dataclass
class FactEntry:
    fact_id: str
    type: str
    exact_text: str
    start: int
    end: int
    protected: bool = True


@dataclass
class EntityEntry:
    type: str
    canonical_name: str
    first_position: int
    aliases: list = field(default_factory=list)


@dataclass
class QuoteEntry:
    speaker: str
    quote: str
    start: int
    end: int


@dataclass
class DocumentContextCapsule:
    document_id: str
    source_checksum: str
    document_revision: int
    fact_ledger: list = field(default_factory=list)
    entity_ledger: list = field(default_factory=list)
    quote_ledger: list = field(default_factory=list)
    terminology: list = field(default_factory=list)
    style_capsule: dict = field(default_factory=dict)
    style_capsule_version: str = "v1"

    def protected_fact_ids(self) -> list:
        return [f.fact_id for f in self.fact_ledger if f.protected]


def checksum(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extract_facts(text: str) -> list:
    facts = []
    counter = 0
    for match in _DATE_RE.finditer(text):
        counter += 1
        facts.append(
            FactEntry(f"fact-{counter}", "date", match.group(0), match.start(), match.end())
        )
    for match in _NUMBER_RE.finditer(text):
        token = match.group(0).strip()
        if not token or not any(ch.isdigit() for ch in token):
            continue
        counter += 1
        kind = "percentage" if ("%" in token or "％" in token) else "number"
        facts.append(
            FactEntry(f"fact-{counter}", kind, token, match.start(), match.end())
        )
    return facts


def _extract_entities(text: str) -> list:
    entities = []
    seen = set()
    for match in _PERSON_HINT_RE.finditer(text):
        name = match.group(0)
        if name in seen:
            continue
        seen.add(name)
        entities.append(EntityEntry("person", name, match.start()))
    for match in _ORG_HINT_RE.finditer(text):
        name = match.group(1)
        if name in seen:
            continue
        seen.add(name)
        entities.append(EntityEntry("organization", name, match.start()))
    return entities


def _extract_quotes(text: str) -> list:
    quotes = []
    for match in _QUOTE_RE.finditer(text):
        quotes.append(QuoteEntry("", match.group(1), match.start(), match.end()))
    return quotes


def _style_capsule(text: str) -> dict:
    sentences = [s for s in re.split(r"[。！？!?.]", text) if s.strip()]
    lengths = [len(s) for s in sentences]
    avg = round(sum(lengths) / len(lengths), 1) if lengths else 0
    person = "third" if text.count("他") + text.count("她") > text.count("我") else "first"
    return {
        "averageSentenceLength": avg,
        "narrativePerson": person,
        "sentenceCount": len(sentences),
        "tone": "formal",
    }


def build_capsule(
    text: str, document_id: str, document_revision: int = 1
) -> DocumentContextCapsule:
    return DocumentContextCapsule(
        document_id=document_id,
        source_checksum=checksum(text),
        document_revision=document_revision,
        fact_ledger=_extract_facts(text),
        entity_ledger=_extract_entities(text),
        quote_ledger=_extract_quotes(text),
        style_capsule=_style_capsule(text),
    )
