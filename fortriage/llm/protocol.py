"""Core types for the LLM provider abstraction layer.

Defines the Protocol (port), configuration dataclass, and exception
hierarchy that all adapters and consumers depend on. No adapter imports
any other adapter; no consumer imports any adapter directly — both sides
depend only on this module's exports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class LLMConfig:
    """Provider-agnostic credentials and model selection.

    Universal fields (``api_key``, ``model``, ``timeout_seconds``) apply to
    every adapter. Adapter-specific parameters live in ``extra`` — each
    adapter validates its required keys at construction (fail-fast), not at
    call time.

    ``api_key`` is validated non-empty at construction via
    ``__post_init__``. An empty or whitespace-only key raises
    ``LLMConfigError`` immediately — no adapter ever receives an invalid
    config.
    """

    api_key: str
    model: str
    timeout_seconds: float
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate universal config invariants at construction time."""
        if not self.api_key or not self.api_key.strip():
            raise LLMConfigError(
                "api_key must be a non-empty string. Check your secrets "
                "configuration."
            )


class LLMConfigError(Exception):
    """Raised for configuration problems detected at adapter construction.

    Missing ``extra`` keys, unknown adapter name, or empty ``api_key`` —
    any issue that can be identified without making a network call. Never
    mixed with runtime API failures (those are ``LLMError``).
    """


class LLMError(Exception):
    """Raised for any runtime API failure: auth, rate limit, timeout,
    transport error, or empty response.

    Messages are normalized — they never contain provider-identifying text
    or raw SDK error messages that could leak implementation details.
    """


@runtime_checkable
class LLMProvider(Protocol):
    """Contract that ALL adapters fulfill, regardless of mechanism.

    Consumers depend only on this Protocol. The two methods correspond to
    the two distinct call paths in the AI Insights feature:
    ``generate_insights`` (structured JSON output) and
    ``send_chat_message`` (free-text follow-up chat).
    """

    def generate_insights(self, context: dict, config: LLMConfig) -> str:
        """Generate structured AI Insights JSON for *context*.

        :param context: The dict produced by
            ``insights_context.build_insights_context()``.
        :param config: Provider credentials/model/timeout.
        :return: Non-empty JSON text conforming to ``InsightsResponse``
            schema.
        :raises LLMError: for any runtime API failure.
        """
        ...

    def send_chat_message(
        self,
        context: dict,
        history: list[dict],
        user_message: str,
        config: LLMConfig,
    ) -> str:
        """Send a follow-up chat message and return the model's reply.

        :param context: The dict produced by
            ``insights_context.build_chat_context()``.
        :param history: Prior turns (``[{"role": ..., "text": ...}]``).
        :param user_message: The user's current input.
        :param config: Provider credentials/model/timeout.
        :return: The model's free-text reply.
        :raises LLMError: for any runtime API failure.
        """
        ...
