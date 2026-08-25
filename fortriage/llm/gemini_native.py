"""Adapter: Google AI Studio (Gemini) via the native ``google.genai`` SDK.

This adapter implements ``LLMProvider`` using the official Gemini SDK.
It is the only module in the project authorized to import ``google.genai``.

Structured output is enforced via ``response_json_schema`` — the model's
output shape is guaranteed by the SDK, not by the model "behaving well".
Chat uses free-text output with a guardrail system instruction.
"""

from __future__ import annotations

import json

from google import genai
from google.genai import types

from fortriage.llm.protocol import LLMConfig, LLMError
from fortriage.llm.schema import InsightsResponse
from fortriage.prompts import load_prompt


def _prune_schema_for_gemini() -> dict:
    """Transform ``InsightsResponse.model_json_schema()`` into Gemini's format.

    Gemini's ``response_json_schema`` accepts a subset of JSON Schema with
    OpenAPI extensions. Specifically:

    - Adds ``propertyOrdering`` (Gemini extension for deterministic key
      order in output).
    - Strips Pydantic-specific metadata keys (``title``, ``$defs``) that
      Gemini does not understand.
    - Keeps only ``type``, ``properties``, ``required``, and ``items``.

    :return: A dict suitable for ``types.GenerateContentConfig.response_json_schema``.
    """
    schema = InsightsResponse.model_json_schema()

    # Gemini wants a flat object schema with propertyOrdering
    pruned: dict = {
        "type": "object",
        "properties": {},
        "required": schema.get("required", []),
        "propertyOrdering": list(schema.get("properties", {}).keys()),
    }

    for prop_name, prop_def in schema.get("properties", {}).items():
        # Each property is array of strings — simplify to Gemini's subset
        clean_prop: dict = {"type": prop_def.get("type", "array")}
        if "items" in prop_def:
            clean_prop["items"] = {"type": prop_def["items"].get("type", "string")}
        pruned["properties"][prop_name] = clean_prop

    return pruned


class GeminiNativeAdapter:
    """LLMProvider implementation using the ``google.genai`` SDK.

    No required ``extra`` keys — the SDK resolves the endpoint internally
    from the API key.
    """

    def __init__(self, config: LLMConfig) -> None:
        """Construct the adapter. No extra keys required.

        :param config: Provider config (api_key already validated non-empty
            by ``LLMConfig.__post_init__``).
        """
        self._config = config

    def generate_insights(self, context: dict, config: LLMConfig) -> str:
        """Generate structured AI Insights JSON via Gemini SDK.

        :param context: The dict from ``build_insights_context()``.
        :param config: Provider credentials/model/timeout.
        :return: Non-empty JSON text conforming to ``InsightsResponse``.
        :raises LLMError: for any SDK failure or empty response.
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
                    response_json_schema=_prune_schema_for_gemini(),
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
        self,
        context: dict,
        history: list[dict],
        user_message: str,
        config: LLMConfig,
    ) -> str:
        """Send a follow-up chat message via Gemini SDK (free-text reply).

        :param context: The dict from ``build_chat_context()``.
        :param history: Prior turns (``[{"role": ..., "text": ...}]``).
        :param user_message: The user's current input.
        :param config: Provider credentials/model/timeout.
        :return: The model's free-text reply.
        :raises LLMError: for any SDK failure.
        """
        try:
            client = genai.Client(api_key=config.api_key)
            guardrail = load_prompt("chat_guardrail.md")
            contents = [
                types.Content(
                    role=turn["role"],
                    parts=[types.Part.from_text(text=turn["text"])],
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
