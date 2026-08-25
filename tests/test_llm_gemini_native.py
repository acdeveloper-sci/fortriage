"""Tests for GeminiNativeAdapter.

Validates: FR-4.1, FR-4.4, FR-4.5, FR-6.1, FR-6.2, FR-6.5
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from fortriage.llm import LLMConfig, LLMError, LLMProvider
from fortriage.llm.gemini_native import GeminiNativeAdapter, _prune_schema_for_gemini


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _make_config(**overrides) -> LLMConfig:
    defaults = {"api_key": "test-key", "model": "test-model", "timeout_seconds": 10.0}
    defaults.update(overrides)
    return LLMConfig(**defaults)


# ── Protocol conformance ─────────────────────────────────────────────────────


class TestProtocolConformance:
    def test_is_llm_provider(self) -> None:
        adapter = GeminiNativeAdapter(_make_config())
        assert isinstance(adapter, LLMProvider)


# ── Schema pruning ───────────────────────────────────────────────────────────


class TestSchemaPruning:
    """FR-6.2: Gemini schema has propertyOrdering, stripped metadata."""

    def test_has_property_ordering(self) -> None:
        schema = _prune_schema_for_gemini()
        assert "propertyOrdering" in schema
        assert schema["propertyOrdering"] == [
            "overview",
            "key_risks",
            "recommended_actions",
        ]

    def test_has_required_keys(self) -> None:
        schema = _prune_schema_for_gemini()
        assert set(schema["required"]) == {
            "overview",
            "key_risks",
            "recommended_actions",
        }

    def test_type_is_object(self) -> None:
        schema = _prune_schema_for_gemini()
        assert schema["type"] == "object"

    def test_properties_are_arrays_of_strings(self) -> None:
        schema = _prune_schema_for_gemini()
        for prop_name in ("overview", "key_risks", "recommended_actions"):
            prop = schema["properties"][prop_name]
            assert prop["type"] == "array"
            assert prop["items"] == {"type": "string"}

    def test_no_pydantic_metadata(self) -> None:
        """Pruned schema should not contain title or $defs keys."""
        schema = _prune_schema_for_gemini()
        assert "title" not in schema
        assert "$defs" not in schema


# ── generate_insights ────────────────────────────────────────────────────────


class TestGenerateInsights:
    """FR-4.4, FR-4.5: generate_insights happy path and error normalization."""

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="prompt text")
    @patch("fortriage.llm.gemini_native.genai")
    def test_happy_path_returns_response_text(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        mock_response = MagicMock()
        mock_response.text = (
            '{"overview":["x"],"key_risks":["y"],"recommended_actions":["z"]}'
        )
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        adapter = GeminiNativeAdapter(_make_config())
        result = adapter.generate_insights({"data": "test"}, _make_config())

        assert result == mock_response.text
        mock_client.models.generate_content.assert_called_once()

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="prompt text")
    @patch("fortriage.llm.gemini_native.genai")
    def test_empty_response_raises_llm_error(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        mock_response = MagicMock()
        mock_response.text = ""
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        adapter = GeminiNativeAdapter(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="prompt text")
    @patch("fortriage.llm.gemini_native.genai")
    def test_sdk_exception_raises_llm_error(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        mock_genai.Client.side_effect = RuntimeError("SDK boom")

        adapter = GeminiNativeAdapter(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())


# ── send_chat_message ────────────────────────────────────────────────────────


class TestSendChatMessage:
    """FR-4.4, FR-4.5: send_chat_message happy path and error normalization."""

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.gemini_native.genai")
    def test_happy_path_returns_reply(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        mock_response = MagicMock()
        mock_response.text = "Here is my answer."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        adapter = GeminiNativeAdapter(_make_config())
        result = adapter.send_chat_message(
            context={"data": "test"},
            history=[{"role": "user", "text": "Hello"}],
            user_message="What is X?",
            config=_make_config(),
        )

        assert result == "Here is my answer."
        mock_client.models.generate_content.assert_called_once()

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.gemini_native.genai")
    def test_none_response_text_returns_empty_string(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        mock_response = MagicMock()
        mock_response.text = None
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        adapter = GeminiNativeAdapter(_make_config())
        result = adapter.send_chat_message(
            context={},
            history=[],
            user_message="Hi",
            config=_make_config(),
        )

        assert result == ""

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.gemini_native.genai")
    def test_sdk_exception_raises_llm_error(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        mock_genai.Client.side_effect = RuntimeError("SDK boom")

        adapter = GeminiNativeAdapter(_make_config())
        with pytest.raises(LLMError):
            adapter.send_chat_message(
                context={},
                history=[],
                user_message="Hi",
                config=_make_config(),
            )

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.gemini_native.genai")
    def test_history_turns_included_in_request(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        """Prior history turns appear in contents, plus the current user
        message as the final turn — matching the contract from the
        original gemini_client.py implementation."""
        mock_response = MagicMock()
        mock_response.text = "reply"
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        history = [
            {"role": "user", "text": "First question?"},
            {"role": "model", "text": "First answer."},
        ]

        adapter = GeminiNativeAdapter(_make_config())
        adapter.send_chat_message(
            context={"kpis": {}},
            history=history,
            user_message="Second question?",
            config=_make_config(),
        )

        _, kwargs = mock_client.models.generate_content.call_args
        contents = kwargs["contents"]
        # 2 history turns + 1 current user turn
        assert len(contents) == 3
        assert contents[0].role == "user"
        assert contents[1].role == "model"
        assert contents[2].role == "user"

    @patch("fortriage.llm.gemini_native.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.gemini_native.genai")
    def test_chat_never_sets_response_schema(
        self, mock_genai: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        """send_chat_message never passes response_mime_type or
        response_json_schema — the chat path uses only the guardrail
        system instruction, not a structural schema constraint."""
        mock_response = MagicMock()
        mock_response.text = "reply"
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        adapter = GeminiNativeAdapter(_make_config())
        adapter.send_chat_message(
            context={},
            history=[],
            user_message="Hi",
            config=_make_config(),
        )

        _, kwargs = mock_client.models.generate_content.call_args
        generation_config = kwargs["config"]
        assert generation_config.response_mime_type is None
        assert generation_config.response_json_schema is None
