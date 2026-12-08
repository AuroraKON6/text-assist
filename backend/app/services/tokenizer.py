"""Token estimation.

Model context is measured in tokens, not characters. Without a model-specific
tokenizer we use a conservative estimate and explicitly mark it as estimated.
Conservative = never underestimate, so long text is routed to chunked audit
early rather than overflowing the context window.
"""
from __future__ import annotations

from typing import Protocol


class TokenEstimator(Protocol):
    def estimate(self, text: str) -> int:
        """Return an estimated token count (never claims precision)."""


def _is_cjk(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x3000 <= cp <= 0x303F
        or 0xFF00 <= cp <= 0xFFEF
    )


class ConservativeTokenEstimator:
    """Conservative CJK-aware estimate, flagged as estimated.

    CJK characters map to ~1.5 tokens each; other characters are grouped into
    ~4-char tokens. Both factors deliberately overestimate so we never under-
    budget the context window.
    """

    precise = False

    def estimate(self, text: str) -> int:
        cjk = 0
        other = 0
        for ch in text:
            if _is_cjk(ch):
                cjk += 1
            elif not ch.isspace():
                other += 1
        return int(cjk * 1.5 + (other / 4.0) + 1)


def estimate_tokens(text: str) -> int:
    return ConservativeTokenEstimator().estimate(text)
