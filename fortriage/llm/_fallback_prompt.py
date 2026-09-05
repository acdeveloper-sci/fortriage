"""Shared fallback JSON instruction for adapters without schema enforcement.

Used by ``ChatCompletionsPlug`` and ``ResponsesAPIPlug`` when
``structured_output_supported`` is ``False`` in the active profile. A single
source of truth for the prompt-level JSON format instruction, so both
adapters share the same wording and constraints.
"""

from __future__ import annotations

FALLBACK_JSON_INSTRUCTION: str = (
    "You MUST respond with ONLY a valid JSON object containing exactly "
    "three keys:\n"
    '- "overview": array of at least 1 non-empty string\n'
    '- "key_risks": array of at least 1 non-empty string\n'
    '- "recommended_actions": array of 1 to 3 non-empty strings\n'
    "No array may be empty. No markdown, no explanation, no wrapping "
    "— raw JSON only."
)
"""Prompt-level instruction appended to the system prompt when the provider
does not support structured output (json_schema) at the protocol level."""
