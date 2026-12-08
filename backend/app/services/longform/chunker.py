"""Boundary-aware chunking for longform processing.

Splits by section/heading, then paragraph, then full sentence, and only as a
last resort token-safe hard cut. Never cuts inside a sentence or a Unicode
surrogate pair. Each chunk carries global start/end plus adjacent raw context
(previousTail/nextHead) and the ids of protected facts it contains.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.longform.capsule import DocumentContextCapsule

_HEADING_RE = re.compile(r"^(第[一二三四五六七八九十百\d]+[章节部分]|#{1,3}\s|.+\n=+)")


@dataclass
class LongChunk:
    chunk_id: str
    sequence: int
    global_start: int
    global_end: int
    content: str
    previous_tail: str = ""
    next_head: str = ""
    section_context: str = ""
    protected_fact_ids: list = field(default_factory=list)


def _safe_boundary(text: str, index: int) -> int:
    if 0 < index < len(text):
        cp = ord(text[index - 1])
        if 0xD800 <= cp <= 0xDBFF:
            return index + 1
    return index


def _section_spans(text: str) -> list[tuple[int, int, str]]:
    lines = text.split("\n")
    spans = []
    current_start = 0
    current_heading = ""
    offset = 0
    for line in lines:
        line_end = offset + len(line)
        if _HEADING_RE.match(line.strip()) and line.strip():
            if line_end > current_start:
                spans.append((current_start, offset, current_heading))
            current_start = offset
            current_heading = line.strip()
        offset = line_end + 1
    spans.append((current_start, len(text), current_heading))
    return [(s, e, h) for s, e, h in spans if e > s]


def _split_span(text: str, start: int, end: int, max_chars: int) -> list[tuple[int, int]]:
    """Split one section span into paragraph/sentence-bounded sub-chunks."""
    chunks = []
    pos = start
    while pos < end:
        limit = min(pos + max_chars, end)
        if limit >= end:
            chunks.append((pos, end))
            break
        limit = _safe_boundary(text, limit)
        window_start = pos + max_chars // 2
        cut = text.rfind("\n", window_start, limit)
        if cut <= pos:
            cut = -1
            for sep in "。！？!?.;；":
                cut = max(cut, text.rfind(sep, window_start, limit))
            if cut <= pos:
                cut = limit
            else:
                cut += 1
        cut = _safe_boundary(text, cut)
        chunks.append((pos, cut))
        pos = cut
    return chunks


def chunk_longform(
    text: str,
    capsule: DocumentContextCapsule,
    max_chars: int,
    boundary_chars: int,
) -> list[LongChunk]:
    # Collect sentence/section-bounded sub-spans, then pack greedily so that
    # several small adjacent sections share one chunk up to the token budget.
    sub_spans: list[tuple[int, int, str]] = []
    for sec_start, sec_end, heading in _section_spans(text):
        sub_spans.extend(
            (s, e, heading) for s, e in _split_span(text, sec_start, sec_end, max_chars)
        )

    chunks: list[LongChunk] = []
    sequence = 0
    cur_start = None
    cur_end = None
    cur_heading = ""
    for start, end, heading in sub_spans:
        if cur_start is None:
            cur_start, cur_end, cur_heading = start, end, heading
        elif (end - cur_start) <= max_chars:
            cur_end = end
            cur_heading = cur_heading or heading
        else:
            sequence += 1
            chunks.append(_make_chunk(text, capsule, sequence, cur_start, cur_end,
                                      cur_heading, boundary_chars))
            cur_start, cur_end, cur_heading = start, end, heading
    if cur_start is not None:
        sequence += 1
        chunks.append(_make_chunk(text, capsule, sequence, cur_start, cur_end,
                                  cur_heading, boundary_chars))
    return chunks


def _make_chunk(
    text: str,
    capsule: DocumentContextCapsule,
    sequence: int,
    start: int,
    end: int,
    heading: str,
    boundary_chars: int,
) -> LongChunk:
    prev_tail = text[max(start - boundary_chars, 0) : start]
    next_head = text[end : min(end + boundary_chars, len(text))]
    fact_ids = [
        f.fact_id for f in capsule.fact_ledger if f.start >= start and f.end <= end
    ]
    return LongChunk(
        chunk_id=f"chunk-{sequence}",
        sequence=sequence,
        global_start=start,
        global_end=end,
        content=text[start:end],
        previous_tail=prev_tail,
        next_head=next_head,
        section_context=heading,
        protected_fact_ids=fact_ids,
    )
