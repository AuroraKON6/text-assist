"""TokenBudgetManager: dynamic token budget per selected model profile.

Context is measured in tokens, never characters. The manager reserves space for
the system prompt, the global context capsule, structured output, one JSON
repair, and a safety margin, so a model that claims a 1M window is never fed a
raw 1M-char document in one request.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings
from app.services.tokenizer import estimate_tokens


@dataclass
class TokenBudget:
    context_window_tokens: int
    reserved_system_prompt_tokens: int
    reserved_global_capsule_tokens: int
    reserved_output_tokens: int
    reserved_repair_tokens: int
    safety_margin_tokens: int
    available_input_tokens: int
    chunk_target_tokens: int
    overlap_tokens: int
    soft_threshold_tokens: int
    hard_threshold_tokens: int


class TokenBudgetManager:
    def __init__(self, context_window_tokens: int | None = None):
        self._context_window = context_window_tokens

    def budget(self, system_prompt: str = "") -> TokenBudget:
        settings = get_settings()
        context_window = (
            self._context_window or settings.llm_context_window_tokens
        )
        reserved_system = max(1, estimate_tokens(system_prompt)) if system_prompt else 1000
        reserved_capsule = settings.global_context_max_tokens
        reserved_output = settings.reserved_output_tokens
        reserved_repair = settings.reserved_repair_tokens
        safety_margin = int(context_window * settings.context_safety_margin_ratio)

        available = (
            context_window
            - reserved_system
            - reserved_capsule
            - reserved_output
            - reserved_repair
            - safety_margin
        )
        available = max(1000, available)
        return TokenBudget(
            context_window_tokens=context_window,
            reserved_system_prompt_tokens=reserved_system,
            reserved_global_capsule_tokens=reserved_capsule,
            reserved_output_tokens=reserved_output,
            reserved_repair_tokens=reserved_repair,
            safety_margin_tokens=safety_margin,
            available_input_tokens=available,
            chunk_target_tokens=settings.longform_chunk_target_tokens,
            overlap_tokens=settings.longform_chunk_overlap_tokens,
            soft_threshold_tokens=int(context_window * settings.soft_threshold_ratio),
            hard_threshold_tokens=int(context_window * settings.hard_threshold_ratio),
        )

    def needs_longform(self, text: str, system_prompt: str = "") -> bool:
        settings = get_settings()
        if not settings.context_compression_enabled:
            return False
        b = self.budget(system_prompt)
        return estimate_tokens(text) > min(
            b.available_input_tokens, settings.long_document_threshold_tokens
        )
