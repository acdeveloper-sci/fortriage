"""Tests for ResponsesAPIPlug.

Validates: FR-4.3, FR-4.4, FR-4.5, FR-6.1, FR-6.4, FR-6.5, FR-6.6

Schema enforcement verification record (FR-6.6):
    As of this implementation, Groq's /responses endpoint has NOT been
    verified to support schema-forced output. The adapter uses the FALLBACK
    PATH: prompt-level JSON instructions + post-validation via
    InsightsResponse.model_validate_json() at the consumer layer. If Groq
    adds schema enforcement support in the future, this adapter and these
    tests should be updated accordingly.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest
import requests

from fortriage.llm import LLMConfig, LLMConfigError, LLMError, LLMProvider
from fortriage.llm.responses_api import ResponsesAPIPlug, _extract_text_from_response


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _make_config(**overrides) -> LLMConfig:
    defaults = {
        "api_key": "test-key",
        "model": "test-model",
        "timeout_seconds": 10.0,
        "extra": {"base_url": "https://api.groq.com/openai/v1"},
    }
    defaults.update(overrides)
    return LLMConfig(**defaults)


def _mock_success_response_output_text(text: str) -> MagicMock:
    """Mock response using output_text shortcut."""
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"output_text": text}
    return mock_resp


def _mock_success_response_output_array(texts: list[str]) -> MagicMock:
    """Mock response using output array with message-type content items."""
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "output": [
            {"type": "message", "content": [{"type": "text", "text": t}]} for t in texts
        ]
    }
    return mock_resp


# ── Construction validation ──────────────────────────────────────────────────


class TestConstruction:
    def test_missing_base_url_raises_config_error(self) -> None:
        config = LLMConfig(api_key="key", model="m", timeout_seconds=10.0, extra={})
        with pytest.raises(LLMConfigError):
            ResponsesAPIPlug(config)

    def test_empty_base_url_raises_config_error(self) -> None:
        config = LLMConfig(
            api_key="key", model="m", timeout_seconds=10.0, extra={"base_url": ""}
        )
        with pytest.raises(LLMConfigError):
            ResponsesAPIPlug(config)

    def test_whitespace_only_base_url_raises_config_error(self) -> None:
        config = LLMConfig(
            api_key="key",
            model="m",
            timeout_seconds=10.0,
            extra={"base_url": "   "},
        )
        with pytest.raises(LLMConfigError):
            ResponsesAPIPlug(config)

    def test_valid_config_constructs_successfully(self) -> None:
        adapter = ResponsesAPIPlug(_make_config())
        assert isinstance(adapter, LLMProvider)


# ── Schema pruning / fallback path documentation (FR-6.6) ────────────────────


class TestSchemaPruningFallback:
    """FR-6.4, FR-6.6: ResponsesAPIPlug uses prompt+post-validation fallback.

    VERIFICATION RECORD: Groq /responses does NOT use schema enforcement
    at protocol level. The adapter relies on prompt instructions to request
    JSON output. Structural guarantee comes from
    InsightsResponse.model_validate_json() at the consumer layer, not from
    the provider.
    """

    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_generate_insights_sends_json_instruction_in_prompt(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        """The payload instructions contain explicit JSON format request
        with non-empty constraints for all three arrays."""
        mock_post.return_value = _mock_success_response_output_text(
            '{"overview":["x"]}'
        )

        adapter = ResponsesAPIPlug(_make_config())
        adapter.generate_insights({"data": "test"}, _make_config())

        call_kwargs = mock_post.call_args
        payload = call_kwargs.kwargs.get("json") or call_kwargs[1].get("json")
        instructions = payload["instructions"]
        assert "overview" in instructions
        assert "key_risks" in instructions
        assert "recommended_actions" in instructions
        # Verify non-empty constraints are explicitly stated
        assert "at least 1" in instructions
        assert "1 to 3" in instructions
        assert "No array may be empty" in instructions


# ── generate_insights ────────────────────────────────────────────────────────


class TestGenerateInsights:
    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_happy_path_output_text(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        expected = '{"overview":["x"],"key_risks":["y"],"recommended_actions":["z"]}'
        mock_post.return_value = _mock_success_response_output_text(expected)

        adapter = ResponsesAPIPlug(_make_config())
        result = adapter.generate_insights({"data": "test"}, _make_config())

        assert result == expected

    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_happy_path_output_array(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.return_value = _mock_success_response_output_array(
            ["Part 1", "Part 2"]
        )

        adapter = ResponsesAPIPlug(_make_config())
        result = adapter.generate_insights({"data": "test"}, _make_config())

        assert "Part 1" in result
        assert "Part 2" in result

    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_empty_response_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.return_value = _mock_success_response_output_text("")

        adapter = ResponsesAPIPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_timeout_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.side_effect = requests.exceptions.Timeout("timed out")

        adapter = ResponsesAPIPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_connection_error_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.side_effect = requests.exceptions.ConnectionError("refused")

        adapter = ResponsesAPIPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())

    @patch("fortriage.llm.responses_api.load_prompt", return_value="prompt")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_http_error_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = requests.exceptions.HTTPError("429")
        mock_post.return_value = mock_resp

        adapter = ResponsesAPIPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.generate_insights({"data": "test"}, _make_config())


# ── send_chat_message ────────────────────────────────────────────────────────


class TestSendChatMessage:
    @patch("fortriage.llm.responses_api.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_happy_path_returns_reply(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.return_value = _mock_success_response_output_text("My answer.")

        adapter = ResponsesAPIPlug(_make_config())
        result = adapter.send_chat_message(
            context={"data": "test"},
            history=[{"role": "user", "text": "Hello"}],
            user_message="What is X?",
            config=_make_config(),
        )

        assert result == "My answer."

    @patch("fortriage.llm.responses_api.load_prompt", return_value="guardrail")
    @patch("fortriage.llm.responses_api.requests.post")
    def test_sdk_exception_raises_llm_error(
        self, mock_post: MagicMock, mock_prompt: MagicMock
    ) -> None:
        mock_post.side_effect = requests.exceptions.Timeout("boom")

        adapter = ResponsesAPIPlug(_make_config())
        with pytest.raises(LLMError):
            adapter.send_chat_message(
                context={}, history=[], user_message="Hi", config=_make_config()
            )


# ── Response extraction edge cases ───────────────────────────────────────────


class TestExtractTextFromResponse:
    """_extract_text_from_response handles various payload shapes."""

    def test_output_text_string(self) -> None:
        assert _extract_text_from_response({"output_text": "hello"}) == "hello"

    def test_output_array_message_type_only(self) -> None:
        data = {"output": [{"type": "message", "content": [{"text": "world"}]}]}
        assert _extract_text_from_response(data) == "world"

    def test_output_array_skips_reasoning_type(self) -> None:
        data = {
            "output": [
                {"type": "reasoning", "content": [{"text": "thinking..."}]},
                {"type": "message", "content": [{"text": "final answer"}]},
            ]
        }
        assert _extract_text_from_response(data) == "final answer"

    def test_output_array_multiple_messages(self) -> None:
        data = {
            "output": [
                {"type": "message", "content": [{"text": "A"}]},
                {"type": "message", "content": [{"text": "B"}]},
            ]
        }
        assert _extract_text_from_response(data) == "A\n\nB"

    def test_none_payload_raises_llm_error(self) -> None:
        with pytest.raises(LLMError):
            _extract_text_from_response(None)

    def test_list_payload_raises_llm_error(self) -> None:
        with pytest.raises(LLMError):
            _extract_text_from_response([{"unexpected": "list"}])

    def test_empty_output_returns_empty_string(self) -> None:
        assert _extract_text_from_response({"output": []}) == ""

    def test_missing_content_key_skips_item(self) -> None:
        data = {
            "output": [
                {"type": "message", "no_content": True},
                {"type": "message", "content": [{"text": "ok"}]},
            ]
        }
        assert _extract_text_from_response(data) == "ok"

    def test_non_dict_content_items_skipped(self) -> None:
        data = {
            "output": [
                {"type": "message", "content": ["not a dict", {"text": "valid"}]}
            ]
        }
        assert _extract_text_from_response(data) == "valid"

    def test_output_text_preferred_over_output_array(self) -> None:
        """When output_text is present and non-empty, it's used directly."""
        data = {
            "output_text": "fast path",
            "output": [{"type": "message", "content": [{"text": "slow path"}]}],
        }
        assert _extract_text_from_response(data) == "fast path"


# ── Integration contract test (requires GROQ_API_KEY) ────────────────────────


@pytest.mark.skipif(
    not os.getenv("GROQ_API_KEY"),
    reason="GROQ_API_KEY not set — skipping real API integration test",
)
def test_integration_groq_responses_api_generate_insights() -> None:
    """Real call to Groq /responses to verify schema enforcement behavior.

    FR-6.6 verification record — this test produces EVIDENCE of whether
    Groq's /responses endpoint supports schema-forced output or not.

    If this test PASSES: the response was valid JSON matching the expected
    shape (overview, key_risks, recommended_actions), either because:
    (a) Groq enforced the schema at protocol level, or
    (b) the model followed the prompt instructions correctly.

    If this test FAILS with a validation error: Groq did NOT enforce the
    schema and the model did not follow instructions — confirming the
    fallback path is necessary but insufficient alone.

    Either outcome should be recorded in the module docstring of
    responses_api.py to upgrade from "not verified" to "verified".
    """
    from fortriage.llm import InsightsResponse, LLMConfig
    from fortriage.llm.responses_api import ResponsesAPIPlug

    config = LLMConfig(
        api_key=os.environ["GROQ_API_KEY"],
        model="llama-3.3-70b-versatile",
        timeout_seconds=30.0,
        extra={"base_url": "https://api.groq.com/openai/v1"},
    )

    adapter = ResponsesAPIPlug(config)

    # Minimal context that exercises the full path
    context = {
        "kpis": {
            "units_analyzed": 5,
            "legacy_pct_avg": 45.0,
            "dead_code_units": 1,
            "critical_risk_units": 2,
            "direct_migration_candidates": 3,
        },
        "strategy_distribution": {"STANDARD_MIGRATION": 3, "ELIMINATE": 2},
        "core_knots": [],
        "common_coupling_top": [],
        "clone_summary": {},
    }

    raw_text = adapter.generate_insights(context, config)

    # Attempt Pydantic validation — this is the real schema verification
    result = InsightsResponse.model_validate_json(raw_text)

    # If we get here, the response was structurally valid
    assert len(result.overview) >= 1
    assert len(result.key_risks) >= 1
    assert 1 <= len(result.recommended_actions) <= 3
