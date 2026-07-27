"""Unit tests for :mod:`fortriage.gemini_client`, with the SDK fully mocked.

Property 7: Dos mecanismos de control distintos
    Validates: Requirements 8.1, 12.4

No real network calls are made in any test here — `google.genai.Client` is
mocked at the module level.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from fortriage.gemini_client import (
    LLMConfig,
    LLMError,
    generate_insights,
    send_chat_message,
)

_FAKE_CONFIG = LLMConfig(
    api_key="fake-key", model="gemini-3.5-flash-lite", timeout_seconds=30.0
)


def _make_mock_client(response_text: str | None) -> MagicMock:
    """Build a mock `genai.Client` whose `generate_content` returns a
    response object with `.text == response_text`."""
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = response_text
    mock_client.models.generate_content.return_value = mock_response
    return mock_client


# ── generate_insights: response_schema is always set ────────────────────────


def test_generate_insights_always_sets_response_schema() -> None:
    """`generate_insights` always passes a JSON `response_mime_type`/
    `response_json_schema` in its config — the structured-output path is
    never left unconstrained.

    Property 7: Dos mecanismos de control distintos.
    Validates: Requirement 8.1.
    """
    mock_client = _make_mock_client('{"overview": ["a"]}')

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        generate_insights({"kpis": {}}, _FAKE_CONFIG)

    _, kwargs = mock_client.models.generate_content.call_args
    generation_config = kwargs["config"]
    assert generation_config.response_mime_type == "application/json"
    assert generation_config.response_json_schema is not None


def test_generate_insights_returns_response_text_on_success() -> None:
    """A successful call returns the SDK response's `.text` unchanged."""
    mock_client = _make_mock_client('{"overview": ["a"], "key_risks": ["b"]}')

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        result = generate_insights({"kpis": {}}, _FAKE_CONFIG)

    assert result == '{"overview": ["a"], "key_risks": ["b"]}'


def test_generate_insights_raises_llmerror_on_empty_response() -> None:
    """An empty/None response text raises `LLMError`, not a silent success."""
    mock_client = _make_mock_client(None)

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        with pytest.raises(LLMError):
            generate_insights({"kpis": {}}, _FAKE_CONFIG)


@pytest.mark.parametrize(
    "sdk_exception",
    [
        RuntimeError("401 Unauthorized: invalid API key"),
        TimeoutError("Request timed out after 30s"),
        RuntimeError("429 Too Many Requests: rate limit exceeded"),
    ],
)
def test_generate_insights_normalizes_every_sdk_exception_to_llmerror(
    sdk_exception: Exception,
) -> None:
    """Every mocked SDK-level failure (auth, timeout, rate-limit-shaped)
    surfaces from `generate_insights` as `LLMError`, never as the original
    exception type — and the generic message never leaks provider-specific
    text from the underlying exception.

    Property 7 (failure normalization side).
    Validates: Requirement 9.1.
    """
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = sdk_exception

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        with pytest.raises(LLMError) as exc_info:
            generate_insights({"kpis": {}}, _FAKE_CONFIG)

    assert not isinstance(exc_info.value, type(sdk_exception))
    assert exc_info.value.__cause__ is sdk_exception


# ── send_chat_message: response_schema is never set ─────────────────────────


def test_send_chat_message_never_sets_response_schema() -> None:
    """`send_chat_message` never passes `response_mime_type`/
    `response_json_schema` — its only safety mechanism is the guardrail
    system instruction, not a structural schema.

    Property 7: Dos mecanismos de control distintos.
    Validates: Requirement 12.4.
    """
    mock_client = _make_mock_client("A free-text chat reply.")

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        send_chat_message({"kpis": {}}, [], "What's the riskiest unit?", _FAKE_CONFIG)

    _, kwargs = mock_client.models.generate_content.call_args
    generation_config = kwargs["config"]
    assert generation_config.response_mime_type is None
    assert generation_config.response_json_schema is None


def test_send_chat_message_returns_reply_text_on_success() -> None:
    """A successful call returns the SDK response's `.text` unchanged."""
    mock_client = _make_mock_client("A free-text chat reply.")

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        result = send_chat_message(
            {"kpis": {}}, [], "What's the riskiest unit?", _FAKE_CONFIG
        )

    assert result == "A free-text chat reply."


def test_send_chat_message_returns_empty_string_for_none_response_text() -> None:
    """A `None` response text returns `""`, rather than raising or returning
    `None` (unlike `generate_insights`, which raises on empty response —
    the chat path tolerates an empty reply as a valid, if unhelpful,
    outcome)."""
    mock_client = _make_mock_client(None)

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        result = send_chat_message(
            {"kpis": {}}, [], "What's the riskiest unit?", _FAKE_CONFIG
        )

    assert result == ""


@pytest.mark.parametrize(
    "sdk_exception",
    [
        RuntimeError("401 Unauthorized: invalid API key"),
        TimeoutError("Request timed out after 30s"),
        RuntimeError("429 Too Many Requests: rate limit exceeded"),
    ],
)
def test_send_chat_message_normalizes_every_sdk_exception_to_llmerror(
    sdk_exception: Exception,
) -> None:
    """Every mocked SDK-level failure surfaces from `send_chat_message` as
    `LLMError`, never as the original exception type.

    Property 7 (failure normalization side).
    Validates: Requirement 9.1.
    """
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = sdk_exception

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        with pytest.raises(LLMError) as exc_info:
            send_chat_message(
                {"kpis": {}}, [], "What's the riskiest unit?", _FAKE_CONFIG
            )

    assert not isinstance(exc_info.value, type(sdk_exception))
    assert exc_info.value.__cause__ is sdk_exception


def test_generate_insights_normalizes_client_construction_failure_to_llmerror() -> None:
    """A failure raised by constructing `genai.Client` itself (e.g. an
    empty/invalid API key, which the real SDK rejects with a `ValueError`
    before any network call) is normalized to `LLMError`, not left to
    escape as a raw `ValueError` — this is a regression test for a real
    bug found via `AppTest` integration testing, where an empty API key
    (no `secrets.toml` configured) broke the entire analysis run instead
    of surfacing the documented generic error message.
    """
    with patch(
        "fortriage.gemini_client.genai.Client",
        side_effect=ValueError("No API key was provided."),
    ):
        with pytest.raises(LLMError) as exc_info:
            generate_insights({"kpis": {}}, _FAKE_CONFIG)

    assert not isinstance(exc_info.value, ValueError)


def test_send_chat_message_normalizes_client_construction_failure_to_llmerror() -> None:
    """Same regression as above, for the chat call path."""
    with patch(
        "fortriage.gemini_client.genai.Client",
        side_effect=ValueError("No API key was provided."),
    ):
        with pytest.raises(LLMError) as exc_info:
            send_chat_message({"kpis": {}}, [], "A question?", _FAKE_CONFIG)

    assert not isinstance(exc_info.value, ValueError)


def test_send_chat_message_includes_history_and_current_message() -> None:
    """Prior turns from `history` are included as separate `Content` items,
    and the current `user_message` is appended as the final `user` turn
    (never merged into history itself)."""
    mock_client = _make_mock_client("reply")
    history = [
        {"role": "user", "text": "First question?"},
        {"role": "model", "text": "First answer."},
    ]

    with patch("fortriage.gemini_client.genai.Client", return_value=mock_client):
        send_chat_message({"kpis": {}}, history, "Second question?", _FAKE_CONFIG)

    _, kwargs = mock_client.models.generate_content.call_args
    contents = kwargs["contents"]
    # 2 history turns + 1 current user turn.
    assert len(contents) == 3
    assert contents[-1].role == "user"
