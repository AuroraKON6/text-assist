"""LLM provider abstraction."""
from __future__ import annotations

from abc import ABC, abstractmethod


class LLMError(Exception):
    """Base error for LLM calls. Message must be safe to surface to users."""


class LLMOutputError(LLMError):
    """Model output could not be parsed/validated as the expected schema."""


class LLMAuthError(LLMError):
    """Provider rejected credentials (401/403). Do not retry."""


class LLMBusyError(LLMError):
    """The model queue is full; the caller should receive a safe 503."""


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        enable_thinking: bool | None = None,
    ) -> str:
        """Return the raw text completion for a chat-style prompt.

        ``enable_thinking``: None = do not send the parameter (model default),
        True/False = explicitly enable/disable thinking where the protocol
        supports it. Providers without such a parameter must ignore it safely.
        """

    async def aclose(self) -> None:
        return None
