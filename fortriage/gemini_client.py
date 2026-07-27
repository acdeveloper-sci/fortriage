"""Provider adapter for Google AI Studio (Gemini) — AI Insights + chat.

This is the SINGLE module in the project authorized to import
``google.genai``. It exposes the Port/Adapter boundary for LLM access,
mirroring `pipeline.py`'s pattern one level up: `insights_context.py` and
`views/ai_insights.py` never know about the underlying provider, they only
depend on this module's `generate_insights()`/`send_chat_message()`
signatures and the `LLMConfig`/`LLMError` types.

Two distinct control mechanisms, matched to two distinct call paths:
- `generate_insights()`: structured output forced via `response_schema`
  (the model's output shape does not depend on it "behaving well").
- `send_chat_message()`: free text, with `chat_guardrail.md` (loaded via
  `prompts.load_prompt`) as its *only* safety mechanism — no schema
  backstop is applied here, by design.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from google import genai
from google.genai import types

from fortriage.prompts import load_prompt


@dataclass(frozen=True)
class LLMConfig:
    """Provider credentials/model selection.

    Built by the caller from `st.secrets` — this module never imports
    `streamlit` and never reads secrets directly.
    """

    api_key: str
    model: str
    timeout_seconds: float


class LLMError(Exception):
    """Raised for any Gemini API failure: auth, rate limit (free tier —
    1500 req/day), timeout, or transport error. Callers must show a
    generic, provider-agnostic message — never this exception's text."""


_INSIGHTS_RESPONSE_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "overview": {"type": "array", "items": {"type": "string"}},
        "key_risks": {"type": "array", "items": {"type": "string"}},
        "recommended_actions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["overview", "key_risks", "recommended_actions"],
}
"""JSON schema forced on `generate_insights()`'s response via
`response_json_schema`. Deliberately loose on list lengths here (the exact
2-3/1+/1-3 bounds are enforced by
`insights_context.parse_insights_response()`, not by the schema) — the
schema's job is only to guarantee the three keys exist with the right
shape; the semantic bounds are validated in Python, matching this
project's stated preference for the parser as the single source of truth
for those rules."""


def generate_insights(context: dict, config: LLMConfig) -> str:
    """Generate the structured AI Insights response for *context*.

    :param context: The dict returned by
        `insights_context.build_insights_context()` — never a raw
        DataFrame/CSV.
    :param config: Provider credentials/model/timeout.
    :return: Non-empty JSON text conforming to `_INSIGHTS_RESPONSE_SCHEMA`.
    :raises LLMError: for any SDK-level failure (auth, rate limit, timeout,
        transport error) or an empty response — normalized to one
        exception type carrying no provider-identifying text. This
        includes failures raised by constructing `genai.Client` itself
        (e.g. a missing/empty API key raises `ValueError` immediately,
        before any network call) — that construction is deliberately
        inside the same `try` block as the request, not before it.
    """
    try:
        client = genai.Client(api_key=config.api_key)
        system_instruction = "\n\n".join(
            [
                load_prompt("system_domain_framing.md"),
                load_prompt("grounding_excerpt.md"),
                load_prompt("format_rules.md"),
                load_prompt("few_shot_example.md"),
            ]
        )
        response = client.models.generate_content(
            model=config.model,
            contents=json.dumps(context),
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_json_schema=_INSIGHTS_RESPONSE_SCHEMA,
                http_options=types.HttpOptions(
                    timeout=int(config.timeout_seconds * 1000)
                ),
            ),
        )
    except Exception as exc:
        raise LLMError("Failed to generate AI Insights.") from exc
    if not response.text:
        raise LLMError("Empty response from the insights model.")
    return response.text


def send_chat_message(
    context: dict, history: list[dict], user_message: str, config: LLMConfig
) -> str:
    """Send a follow-up chat message and return the model's free-text reply.

    Never sets `response_mime_type`/`response_json_schema` — the chat's
    sole safety mechanism is the `chat_guardrail.md` system instruction
    (loaded via `prompts.load_prompt`), not a structural schema.

    :param context: The dict returned by
        `insights_context.build_chat_context()`.
    :param history: Prior turns already appended to `state.chat_history`
        (each a `{"role": ..., "text": ...}` dict) — never includes the
        current *user_message*, which is appended separately here.
    :param user_message: The user's current chat input.
    :param config: Provider credentials/model/timeout.
    :return: The model's free-text reply, or `""` if the SDK returns no
        text.
    :raises LLMError: for any SDK-level failure, normalized to one
        exception type carrying no provider-identifying text. This
        includes failures raised by constructing `genai.Client` itself
        (e.g. a missing/empty API key raises `ValueError` immediately) —
        that construction is deliberately inside the same `try` block as
        the request, not before it.
    """
    try:
        client = genai.Client(api_key=config.api_key)
        guardrail = load_prompt("chat_guardrail.md")
        contents = [
            types.Content(
                role=turn["role"], parts=[types.Part.from_text(text=turn["text"])]
            )
            for turn in history
        ]
        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text=(
                            f"Context (JSON): {json.dumps(context)}\n\n"
                            f"Question: {user_message}"
                        )
                    )
                ],
            )
        )
        response = client.models.generate_content(
            model=config.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=guardrail,
                http_options=types.HttpOptions(
                    timeout=int(config.timeout_seconds * 1000)
                ),
            ),
        )
    except Exception as exc:
        raise LLMError("Failed to generate a chat reply.") from exc
    return response.text or ""
