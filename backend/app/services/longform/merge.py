"""Chunk merge, boundary smoothing and style-drift detection.

Merge is not string concatenation: it validates chunk completeness/order,
maps local issue positions to global offsets, dedupes overlap, and only then
joins rewritten text. Boundary smoothing may adjust connective sentences but
never protected facts. Style drift compares deterministic style statistics.
"""
from __future__ import annotations

from app.schemas import AuditIssue
from app.services.longform.capsule import DocumentContextCapsule


def merge_chunk_issues(
    chunk_results: list[tuple[int, int, list[AuditIssue]]],
) -> list[AuditIssue]:
    """Map local positions to global and dedupe overlap.

    Each entry is (global_start, global_end, local_issues).
    """
    seen = set()
    merged: list[AuditIssue] = []
    for global_start, _global_end, issues in chunk_results:
        for issue in issues:
            if issue.start is not None:
                issue.start += global_start
            if issue.end is not None:
                issue.end += global_start
            key = (issue.category, issue.exactQuote, issue.start)
            if key in seen:
                continue
            seen.add(key)
            merged.append(issue)
    return merged


def merge_rewrite(chunks: list, results: dict[int, str]) -> tuple[str, list[int]]:
    """Join rewritten chunks in order; return (text, missing_sequences)."""
    missing = [c.sequence for c in chunks if c.sequence not in results]
    ordered = sorted(chunks, key=lambda c: c.sequence)
    parts = [results[c.sequence] for c in ordered if c.sequence in results]
    return "".join(parts), missing


def boundary_smooth(joined: str, protected_quotes: list[str]) -> str:
    """Remove exact-duplicated adjacent boundary sentences only.

    Never touches protected facts/quotes. Conservative: only collapses a
    sentence that is immediately repeated verbatim.
    """
    import re

    sentences = re.split(r"(?<=[。！？!?.])", joined)
    out: list[str] = []
    for sentence in sentences:
        if (
            out
            and sentence.strip()
            and sentence.strip() == out[-1].strip()
            and not any(q in sentence for q in protected_quotes)
        ):
            continue  # drop duplicated transition sentence
        out.append(sentence)
    return "".join(out)


def style_drift(capsule: DocumentContextCapsule, rewritten: str) -> float:
    """Return absolute delta of average sentence length (drift signal)."""
    import re

    def avg(text: str) -> float:
        sentences = [s for s in re.split(r"[。！？!?.]", text) if s.strip()]
        if not sentences:
            return 0.0
        return round(sum(len(s) for s in sentences) / len(sentences), 1)

    return abs(avg(rewritten) - round(capsule.style_capsule.get("averageSentenceLength", 0), 1))
