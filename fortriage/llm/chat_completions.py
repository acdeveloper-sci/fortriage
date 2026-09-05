"""Adapter: OpenAI-compatible Chat Completions API over HTTP.

This adapter implements ``LLMProvider`` using direct HTTP POST requests to
any endpoint exposing the ``/chat/completions`` protocol (OpenAI, Gemini
via compatibility layer, Groq, Azure OpenAI, etc.).

Structured output is enforced via ``response_format`` with a
``json_schema`` envelope when ``structured_output_supported`` is ``True``
(default). When ``False``, the adapter falls back to prompt-level JSON
instructions + post-validation at the consumer layer. Chat always uses
free-text output with a system instruction.
"""

from __future__ import annotations

import json

import requests

from fortriage.llm._fallback_prompt import FALLBACK_JSON_INSTRUCTION
from fortriage.llm.protocol import LLMConfig, LLMConfigError, LLMError
from fortriage.llm.schema import InsightsResponse
from fortriage.prompts import load_prompt


def _prune_schema_for_chat_completions() -> dict:
    """Wrap ``InsightsResponse.model_json_schema()`` in the OpenAI envelope.

    The Chat Completions API expects ``response_format`` shaped as:

    .. code-block:: json

        {
            "type": "json_schema",
            "json_schema": {
                "name": "insights_response",
                "strict": true,
                "schema": { ... }
            }
        }

    The inner schema is derived from Pydantic's output, with
    ``additionalProperties: false`` added (required by OpenAI strict mode)
    and Pydantic metadata (``title``) stripped.

    :return: A dict suitable for the ``response_format`` field in the
        request body.
    """
    schema = InsightsResponse.model_json_schema()

    # Build clean inner schema for OpenAI strict mode
    inner: dict = {
        "type": "object",
        "properties": {},
        "required": schema.get("required", []),
        "additionalProperties": False,
    }

    for prop_name, prop_def in schema.get("properties", {}).items():
        clean_prop: dict = {"type": prop_def.get("type", "array")}
        if "items" in prop_def:
            clean_prop["items"] = {"type": prop_def["items"].get("type", "string")}
        inner["properties"][prop_name] = clean_prop

    return {
        "type": "json_schema",
        "json_schema": {
            "name": "insights_response",
            "strict": True,
            "schema": inner,
        },
    }


class ChatCompletionsPlug:
    """LLMProvider implementation using HTTP POST to ``/chat/completions``.

    Works with any provider exposing the OpenAI Chat Completions protocol:
    OpenAI, Gemini (via compat layer), Groq, Azure OpenAI.

    Required ``extra`` keys: ``base_url``.
    """

    def __init__(self, config: LLMConfig) -> None:
        """Construct the adapter, validating required config.

        :param config: Provider config. ``extra["base_url"]`` must be
            present (api_key already validated by
            ``LLMConfig.__post_init__``). ``extra["structured_output_supported"]``
            controls whether ``response_format`` is sent (default: ``True``).
        :raises LLMConfigError: if ``base_url`` is missing from ``extra``.
        """
        base_url = config.extra.get("base_url")
        if not base_url or not base_url.strip():
            raise LLMConfigError(
                "ChatCompletionsPlug requires 'base_url' in config.extra."
            )
        self._base_url = base_url.strip().rstrip("/")
        self._structured_output = config.extra.get("structured_output_supported", True)
        # Optional: sent to providers that support reasoning control
        # (e.g. Groq with reasoning models). Never hardcoded, never
        # required — omitted from the payload if not in the profile.
        self._reasoning_format = config.extra.get("reasoning_format")

    def generate_insights(self, context: dict, config: LLMConfig) -> str:
        """Generate structured AI Insights JSON via Chat Completions API.

        :param context: The dict from ``build_insights_context()``.
        :param config: Provider credentials/model/timeout.
        :return: Non-empty JSON text conforming to ``InsightsResponse``.
        :raises LLMError: for any HTTP failure or empty response.
        """
        system_instruction = "\n\n".join(
            [
                load_prompt("system_domain_framing.md"),
                load_prompt("grounding_excerpt.md"),
                load_prompt("format_rules.md"),
                load_prompt("few_shot_example.md"),
            ]
        )

        if self._structured_output:
            payload = {
                "model": config.model,
                "messages": [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": json.dumps(context)},
                ],
                "response_format": _prune_schema_for_chat_completions(),
            }
        else:
            payload = {
                "model": config.model,
                "messages": [
                    {
                        "role": "system",
                        "content": f"{system_instruction}\n\n{FALLBACK_JSON_INSTRUCTION}",
                    },
                    {"role": "user", "content": json.dumps(context)},
                ],
            }

        if self._reasoning_format:
            payload["reasoning_format"] = self._reasoning_format

        text = self._post(payload, config)
        if not text:
            raise LLMError("Empty response from the insights model.")
        return text

    def send_chat_message(
        self,
        context: dict,
        history: list[dict],
        user_message: str,
        config: LLMConfig,
    ) -> str:
        """Send a follow-up chat message via Chat Completions (free-text).

        :param context: The dict from ``build_chat_context()``.
        :param history: Prior turns (``[{"role": ..., "text": ...}]``).
        :param user_message: The user's current input.
        :param config: Provider credentials/model/timeout.
        :return: The model's free-text reply.
        :raises LLMError: for any HTTP failure.
        """
        guardrail = load_prompt("chat_guardrail.md")

        messages: list[dict] = [{"role": "system", "content": guardrail}]
        for turn in history:
            messages.append({"role": turn["role"], "content": turn["text"]})
        messages.append(
            {
                "role": "user",
                "content": (
                    f"Context (JSON): {json.dumps(context)}\n\nQuestion: {user_message}"
                ),
            }
        )

        payload = {"model": config.model, "messages": messages}
        if self._reasoning_format:
            payload["reasoning_format"] = self._reasoning_format
        return self._post(payload, config)

    def _post(self, payload: dict, config: LLMConfig) -> str:
        """Send POST request and extract the assistant's text content.

        :param payload: The request body dict.
        :param config: Used for api_key and timeout_seconds.
        :return: The text content from the first choice's message.
        :raises LLMError: for any HTTP or parsing failure.
        """
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.api_key}",
        }

        try:
            response = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=config.timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.Timeout as exc:
            raise LLMError("Request timed out.") from exc
        except requests.exceptions.ConnectionError as exc:
            raise LLMError("Connection failed.") from exc
        except requests.exceptions.HTTPError as exc:
            raise LLMError("HTTP error from provider.") from exc
        except Exception as exc:
            raise LLMError("Unexpected error during API call.") from exc

        # Extract text from standard Chat Completions response shape
        try:
            choices = data.get("choices", [])
            if not choices:
                return ""
            message = choices[0].get("message", {})
            return message.get("content", "") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("Unexpected response structure.") from exc
