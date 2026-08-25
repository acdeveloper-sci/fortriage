"""Tests for ChatCompletionsPlug.

Validates: FR-4.2, FR-4.4, FR-4.5, FR-6.1, FR-6.3, FR-6.5
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from fortriage.llm import LLMConfig, LLMConfigError, LLMError, LLMProvider
from fortriage.llm.chat_completions import (
    ChatCompletionsPlug,
    _prune_schema_for_chat_completions,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _make_config(**overrides) -> LLMConfig:
    defaults = {
        "api_key": "test-key",
        "model": "test-model",
        "timeout_seconds": 10.0,
        "extra": {"base_url": "https://api.example.com/v1"},
    }
    defaults.update(overrides)
    return LLMConfig(**defaults)


def _mock_success_response(content: str) -> MagicMock:
    """Build a mock requests.Response for a successful chat completion."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": content}}]
    }
    return mock_resp


# ── Construction validation ──────────────────────────────────────────────────


class TestConstruction:
    def test_missing_base_url_raises_config_error(self) -> None:
        config = LLMConfig(api_key="key", model="m", timeout_seconds=10.0, extra={})
        with pytest.raises(LLMConfigError):
            ChatCompletionsPlug(config)

    def test_empty_base_url_raises_config_error(self) -> None:
        config = LLMConfig(
            api_key="key", model="m", timeout_seconds=10.0, extra={"base_url": ""}
        )
        with pytest.raises(LLMConfigError):
            ChatCompletionsPlug(config)

    def test_valid_config_constructs_successfully(self) -> None:
        adapter = ChatCompletionsPlug(_make_config())
        assert isinstance(adapter, LLMProvider)

    def test_whitespace_only_base_url_raises_config_error(self) -> None:
        config = LLMConfig(
            api_key="key",
            model="m",
            timeout_seconds=10.0,
            extra={"base_url": "   "},
        )
        with pytest.raises(LLMConfigError):
            ChatCompletionsPlug(config)


# ── Schema pruning ───────────────────────────────────────────────────────────


class TestSchemaPruning:
    """FR-6.3: Chat Completions wraps schema in OpenAI envelope."""

    def test_outer_type_is_json_schema(self) -> None:
        schema = _prune_schema_for_chat_completions()
        assert schema["type"] == "json_schema"

    def test_has_json_schema_key_with_name(self) -> None:
        schema = _prune_schema_for_chat_completions()
        assert schema["json_schema"]["name"] == "insights_response"

    def test_strict_is_true(self) -> None:
        schema = _prune_schema_for_chat_completions()
        assert schema["json_schema"]["strict"] is True

    def test_inner_schema_has_additional_properties_false(self) -> None:
        schema = _prune_schema_for_chat_completions()
        inner = schema["json_schema"]["schema"]
        assert inner["additionalProperties"] is False

    def test_inner_schema_has_all_three_properties(self) -> None:
        schema = _prune_schema_for_chat_completions()
        inner = schema["json_schema"]["schema"]
        assert set(inner["properties"].keys()) == {
            "overview",
            "key_risks",
            "recommended_actions",
        }

    def test_inner_properties_are_arrays_of_strings(self) -> None:
        schema = _prune_schema_for_chat_completions()
        inner = schema["json_schema"]["schema"]
        for prop_name in ("overview", "key_risks", "recommended_actions"):
            prop = inner["properties"][prop_name]
            assert prop["type"] == "array"
            assert prop["items"] == {"type": "string"}

    def test_no_pydantic_metadata(self) -> None:
        schema = _prune_schema_for_chat_completions()
        inner = schema["json_schema"]["schema"]
        assert "title" not in inner
        assert "$defs" not in inner


# ── generate_insights ────────────────────────────────────────────────────────


class TestGenerateInsights:
    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_happy_path_returns_content(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        expected = '{"overview":["x"],"key_risks":["y"],"recommended_actions":["z"]}'
        mock_post.return_value = _mock_success_response(expected)

        adapter = ChatCompletionsPlug(_make_config())
        result = adapter.generate_insights({"data": "test"}, _make_config())

        assert result == expected
        mock_post.assert_called_once()

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_empty_content_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.return_value = _mock_success_response("")

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_timeout_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.side_effect = requests.exceptions.Timeout("timed out")

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_connection_error_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.side_effect = requests.exceptions.ConnectionError("refused")

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_http_error_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = requests.exceptions.HTTPError(
            "429 Rate Limit"
        )
        mock_post.return_value = mock_resp

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())


# ── send_chat_message ────────────────────────────────────────────────────────


class TestSendChatMessage:
    @patch("fortriage.llm.chat_completions.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_happy_path_returns_reply(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.return_value = _mock_success_response("Here is my answer.")

        adapter = ChatCompletionsPlug(_make_config())
        result = adapter.send_chat_message(
            context={"data": "test"},
            history=[{"role": "user", "text": "Hello"}],
            user_message="What is X?",
            config=_make_config(),
        )

        assert result == "Here is my answer."

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_empty_choices_returns_empty_string(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {"choices": []}
        mock_post.return_value = mock_resp

        adapter = ChatCompletionsPlug(_make_config())
        result = adapter.send_chat_message(
            context={}, history=[], user_message="Hi", config=_make_config()
        )

        assert result == ""

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_sdk_exception_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.side_effect = requests.exceptions.Timeout("boom")

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.send_chat_message(
                context={}, history=[], user_message="Hi", config=_make_config()
            )


# ── Unexpected response shape ────────────────────────────────────────────────


class TestUnexpectedResponseShape:
    """Responses with non-dict body must raise LLMError, not raw exceptions."""

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_list_response_body_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = [{"unexpected": "list"}]
        mock_post.return_value = mock_resp

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.chat_completions.load_prompt", return_value="prompt")
    @patch("fortriage.llm.chat_completions.requests.post")
    def test_none_response_body_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = None
        mock_post.return_value = mock_resp

        adapter = ChatCompletionsPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())
