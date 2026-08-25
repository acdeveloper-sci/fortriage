"""Adapter: Responses API over HTTP (``POST /responses``).

This adapter implements ``LLMProvider`` using direct HTTP POST requests to
any endpoint exposing the Responses API protocol (OpenAI, Groq at
``https://api.groq.com/openai/v1/responses``, and future providers).

Structured output: as of this implementation, Groq's ``/responses``
endpoint has NOT been verified to support schema enforcement via
``response_format`` or equivalent. The adapter uses the **fallback path**:
prompt-level instructions request JSON output, and the raw response is
post-validated via ``InsightsResponse.model_validate_json()`` at the
consumer layer. This means ``generate_insights`` does NOT guarantee
structurally valid JSON at the protocol level — the guarantee comes from
Pydantic validation after the call.

NOTE — Schema enforcement verification record (FR-6.6):
    Groq ``/responses`` was tested for free-text generation only (verified
    in external harness ``main_production.py``). Schema-forced output was
    NOT tested against this endpoint. If Groq adds schema support in the
    future, this adapter should be updated to use it and this note revised.
"""

from __future__ import annotations

import json

import requests

from fortriage.llm.protocol import LLMConfig, LLMConfigError, LLMError
from fortriage.prompts import load_prompt


class ResponsesAPIPlug:
    """LLMProvider implementation using HTTP POST to ``/responses``.

    Works with providers exposing the Responses API protocol (e.g. Groq at
    ``https://api.groq.com/openai/v1``).

    Required ``extra`` keys: ``base_url``.
    """

    def __init__(self, config: LLMConfig) -> None:
        """Construct the adapter, validating required config.

        :param config: Provider config. ``extra["base_url"]`` must be
            present and non-whitespace (api_key already validated by
            ``LLMConfig.__post_init__``).
        :raises LLMConfigError: if ``base_url`` is missing, empty, or
            whitespace-only from ``extra``.
        """
        base_url = config.extra.get("base_url")
        if not base_url or not base_url.strip():
            raise LLMConfigError(
                "ResponsesAPIPlug requires 'base_url' in config.extra."
            )
        self._base_url = base_url.strip().rstrip("/")

    def generate_insights(self, context: dict, config: LLMConfig) -> str:
        """Generate AI Insights JSON via Responses API (fallback path).

        Uses prompt-level instructions to request JSON output. The raw
        response text is returned as-is — structural validation is
        performed by the consumer via ``InsightsResponse.model_validate_json()``.

        :param context: The dict from ``build_insights_context()``.
        :param config: Provider credentials/model/timeout.
        :return: Non-empty text (expected to be JSON, validated by caller).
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

        # Fallback path: instruct via prompt to produce JSON (no schema
        # enforcement at protocol level for this endpoint).
        json_instruction = (
            "You MUST respond with ONLY a valid JSON object containing exactly "
            "three keys:\n"
            '- "overview": array of at least 1 non-empty string\n'
            '- "key_risks": array of at least 1 non-empty string\n'
            '- "recommended_actions": array of 1 to 3 non-empty strings\n'
            "No array may be empty. No markdown, no explanation, no wrapping "
            "— raw JSON only."
        )

        payload = {
            "model": config.model,
            "input": json.dumps(context),
            "instructions": f"{system_instruction}\n\n{json_instruction}",
        }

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
        """Send a follow-up chat message via Responses API (free-text).

        :param context: The dict from ``build_chat_context()``.
        :param history: Prior turns (``[{"role": ..., "text": ...}]``).
        :param user_message: The user's current input.
        :param config: Provider credentials/model/timeout.
        :return: The model's free-text reply.
        :raises LLMError: for any HTTP failure.
        """
        guardrail = load_prompt("chat_guardrail.md")

        # Build a single input string combining context, history, and question
        history_text = "\n".join(f"{turn['role']}: {turn['text']}" for turn in history)
        input_text = (
            f"Context (JSON): {json.dumps(context)}\n\n"
            f"Conversation history:\n{history_text}\n\n"
            f"Question: {user_message}"
        )

        payload = {
            "model": config.model,
            "input": input_text,
            "instructions": guardrail,
        }

        return self._post(payload, config)

    def _post(self, payload: dict, config: LLMConfig) -> str:
        """Send POST request to ``/responses`` and extract text content.

        :param payload: The request body dict.
        :param config: Used for api_key and timeout_seconds.
        :return: The extracted text content from the response.
        :raises LLMError: for any HTTP, parsing, or shape failure.
        """
        url = f"{self._base_url}/responses"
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

        return _extract_text_from_response(data)


def _extract_text_from_response(data: object) -> str:
    """Extract text from a Responses API response payload.

    The Responses API returns either ``output_text`` (string shortcut) or
    ``output`` (array of message objects with ``content`` arrays). This
    function handles both shapes, hardened against unexpected structures.

    :param data: The parsed JSON response body.
    :return: Concatenated text content from the response.
    :raises LLMError: if the response shape is unexpected or contains no
        text content.
    """
    try:
        if not isinstance(data, dict):
            raise LLMError("Unexpected response structure: not a dict.")

        # Fast path: output_text is a string shortcut in newer responses
        output_text = data.get("output_text")
        if isinstance(output_text, str):
            return output_text

        # Full path: output is a list of message objects
        output = data.get("output")
        if not isinstance(output, list):
            return ""

        text_parts: list[str] = []
        for message in output:
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            if not isinstance(content, list):
                continue
            for item in content:
                if not isinstance(item, dict):
                    continue
                text = item.get("text")
                if isinstance(text, str):
                    text_parts.append(text)

        return "\n\n".join(text_parts)
    except LLMError:
        raise
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMError("Unexpected response structure.") from exc
