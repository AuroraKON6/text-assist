"""Long-document chunking for audit.

Splits the full text into chunks that record their global ``start``/``end``
offsets in the original document. Order of preference: paragraph boundary,
then sentence boundary, then hard character cut. Adjacent chunks keep a small
overlap for context. Never splits inside a Unicode surrogate pair.
"""
from __future__ import annotations

from dataclasses import dataclass

_SENTENCE_ENDS = "。！？!?.;；"


@dataclass
class Chunk:
    text: str
    start: int
    end: int


def _safe_boundary(text: str, index: int) -> int:
    """Avoid cutting between a surrogate pair."""
    if 0 < index < len(text):
        cp = ord(text[index - 1])
        if 0xD800 <= cp <= 0xDBFF:  # previous char is a high surrogate
            return index + 1
    return index


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    start = 0
    for index, ch in enumerate(text):
        if ch == "\n":
            if index > start:
                spans.append((start, index))
            start = index + 1
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def _hard_split(text: str, start: int, end: int, max_chars: int) -> list[Chunk]:
    chunks = []
    pos = start
    while pos < end:
        cut = min(pos + max_chars, end)
        cut = _safe_boundary(text, cut)
        chunks.append(Chunk(text[pos:cut], pos, cut))
        pos = cut
    return chunks


def chunk_text(
    content: str, target_tokens: int, overlap_tokens: int = 0
) -> list[Chunk]:
    """Split ``content`` into chunks with global offsets.

    ``target_tokens`` is converted to a conservative character budget
    (CJK-heavy ~1.5 tokens/char). ``overlap_tokens`` chars of the previous
    chunk tail are carried into the next chunk.
    """
    if not content:
        return []
    max_chars = max(64, int(target_tokens / 1.5))
    overlap_chars = max(0, int(overlap_tokens))
    n = len(content)
    chunks: list[Chunk] = []
    pos = 0
    while pos < n:
        end = min(pos + max_chars, n)
        if end < n:
            end = _safe_boundary(content, end)
            # Prefer a paragraph boundary in the second half of the window.
            window_start = pos + max_chars // 2
            cut = content.rfind("\n", window_start, end)
            if cut <= pos:
                cut = -1
                for sep in _SENTENCE_ENDS:
                    cand = content.rfind(sep, window_start, end)
                    cut = max(cut, cand)
                if cut <= pos:
                    cut = end
                else:
                    cut += 1
            else:
                cut += 1
            end = _safe_boundary(content, cut)
        chunks.append(Chunk(content[pos:end], pos, end))
        if end >= n:
            break
        next_start = end - overlap_chars
        if next_start <= pos:
            next_start = end
        pos = next_start
    return chunks
