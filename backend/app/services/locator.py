"""Locate ``exactQuote`` spans inside the original content.

The model only returns ``exactQuote`` and ``occurrence``; the backend computes
character offsets. If the quote cannot be found, offsets are ``None`` — we
never fabricate positions.
"""
from __future__ import annotations


def locate_quote(
    content: str, quote: str, occurrence: int = 1
) -> tuple[int | None, int | None]:
    """Return ``(start, end)`` for the nth occurrence of ``quote``.

    ``occurrence`` is 1-based. Returns ``(None, None)`` when the quote is
    empty or cannot be found the requested number of times.
    """
    if not quote:
        return None, None
    occurrence = max(occurrence, 1)

    start = content.find(quote)
    count = 1
    while start != -1:
        if count == occurrence:
            return start, start + len(quote)
        count += 1
        start = content.find(quote, start + 1)
    return None, None
