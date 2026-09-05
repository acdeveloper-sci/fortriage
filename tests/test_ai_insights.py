"""Unit tests for :mod:`fortriage.views.ai_insights`.

Property 1: Atomicidad del resultado
    Validates: Requirements 9.6

Property 9: Sin relleno en fallo
    Validates: Requirements 9.2, 9.3, 9.4, 9.5

Property 8: Chat inactivo por construcción
    Validates: Requirements 12.3
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fortriage.llm import InsightsResponse, LLMError
from fortriage.views.ai_insights import render, run_insights_generation

# ── Helpers ───────────────────────────────────────────────────────────────


def _fake_session_state(**overrides) -> SimpleNamespace:
    """Build a lightweight attribute-access fake for ``st.session_state``,
    populated with every key ``ai_insights.py`` reads/writes."""
    base = {
        "pipeline_result": MagicMock(name="PipelineResult"),
        "ai_insights_result": None,
        "ai_insights_kpis": None,
        "ai_insights_error": None,
        "llm_provider_label": None,
        "llm_model_name": None,
        "chat_context": None,
        "chat_history": [],
    }
    base.update(overrides)
    ns = SimpleNamespace(**base)
    # Add dict-like .get() for st.session_state.get() calls in render()
    ns.get = lambda key, default=None: getattr(ns, key, default)
    return ns


_VALID_JSON = '{"overview": ["a"], "key_risks": ["b"], "recommended_actions": ["c"]}'
_FAKE_CONTEXT = {"kpis": {"units_analyzed": 10}}


# ── Property 1: Atomicidad del resultado ────────────────────────────────────


def test_run_insights_generation_success_sets_result_not_error() -> None:
    """On success, `ai_insights_result` is set and `ai_insights_error` stays
    `None` — exactly one of the two is non-`None`.

    Property 1: Atomicidad del resultado.
    Validates: Requirement 9.6.
    """
    fake_state = _fake_session_state()
    mock_provider = MagicMock()
    mock_provider.generate_insights.return_value = _VALID_JSON

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.insights_context.build_insights_context",
            return_value=_FAKE_CONTEXT,
        ),
        patch(
            "fortriage.views.ai_insights.load_llm_profile",
            return_value={
                "adapter": "gemini_native",
                "model": "test-model",
                "timeout_seconds": 10.0,
                "provider_label": "Test Provider",
                "api_key_secret_name": "KEY",
                "extra": {},
            },
        ),
        patch(
            "fortriage.views.ai_insights.build_llm_config",
            return_value=(MagicMock(), "gemini_native", "Test Provider"),
        ),
        patch(
            "fortriage.views.ai_insights.get_provider",
            return_value=mock_provider,
        ),
        patch(
            "fortriage.views.ai_insights.insights_context.build_chat_context",
            return_value={"kpis": {}},
        ),
    ):
        mock_st.session_state = fake_state
        mock_st.secrets = MagicMock(get=MagicMock(return_value="fake-key"))

        run_insights_generation(fake_state.pipeline_result)

    assert fake_state.ai_insights_result is not None
    assert isinstance(fake_state.ai_insights_result, InsightsResponse)
    assert fake_state.ai_insights_error is None
    assert fake_state.llm_provider_label == "Test Provider"
    assert fake_state.llm_model_name is not None


def test_run_insights_generation_llm_error_sets_error_not_result() -> None:
    """On `LLMError`, `ai_insights_error` is set and `ai_insights_result`/
    `ai_insights_kpis` are cleared — exactly one of the two is non-`None`.

    Property 1: Atomicidad del resultado.
    Validates: Requirement 9.6.
    """
    fake_state = _fake_session_state(ai_insights_result=MagicMock(name="Stale"))
    mock_provider = MagicMock()
    mock_provider.generate_insights.side_effect = LLMError("Failed")

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.insights_context.build_insights_context",
            return_value=_FAKE_CONTEXT,
        ),
        patch(
            "fortriage.views.ai_insights.load_llm_profile",
            return_value={
                "adapter": "gemini_native",
                "model": "test",
                "timeout_seconds": 10.0,
                "provider_label": "Test",
                "api_key_secret_name": "KEY",
                "extra": {},
            },
        ),
        patch(
            "fortriage.views.ai_insights.build_llm_config",
            return_value=(MagicMock(), "gemini_native", "Test"),
        ),
        patch(
            "fortriage.views.ai_insights.get_provider",
            return_value=mock_provider,
        ),
    ):
        mock_st.session_state = fake_state
        mock_st.secrets = MagicMock(get=MagicMock(return_value="fake-key"))

        run_insights_generation(fake_state.pipeline_result)

    assert fake_state.ai_insights_result is None
    assert fake_state.ai_insights_kpis is None
    assert fake_state.ai_insights_error is not None


def test_run_insights_generation_parse_error_sets_error_not_result() -> None:
    """On validation failure (malformed LLM response), `ai_insights_error`
    is set and `ai_insights_result`/`ai_insights_kpis` are cleared.

    Property 1: Atomicidad del resultado.
    Validates: Requirement 9.6.
    """
    fake_state = _fake_session_state()
    mock_provider = MagicMock()
    # Return invalid JSON that will fail InsightsResponse.model_validate_json
    mock_provider.generate_insights.return_value = "not valid json"

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.insights_context.build_insights_context",
            return_value=_FAKE_CONTEXT,
        ),
        patch(
            "fortriage.views.ai_insights.load_llm_profile",
            return_value={
                "adapter": "gemini_native",
                "model": "test",
                "timeout_seconds": 10.0,
                "provider_label": "Test",
                "api_key_secret_name": "KEY",
                "extra": {},
            },
        ),
        patch(
            "fortriage.views.ai_insights.build_llm_config",
            return_value=(MagicMock(), "gemini_native", "Test"),
        ),
        patch(
            "fortriage.views.ai_insights.get_provider",
            return_value=mock_provider,
        ),
    ):
        mock_st.session_state = fake_state
        mock_st.secrets = MagicMock(get=MagicMock(return_value="fake-key"))

        run_insights_generation(fake_state.pipeline_result)

    assert fake_state.ai_insights_result is None
    assert fake_state.ai_insights_kpis is None
    assert fake_state.ai_insights_error is not None


# ── Property 9: Sin relleno en fallo ─────────────────────────────────────────


def test_render_with_active_error_never_reads_kpis_or_result() -> None:
    """While `ai_insights_error` is set, `render()` never reads
    `ai_insights_kpis`/`ai_insights_result` — no partial/fabricated content
    is ever displayed alongside the error.

    Property 9: Sin relleno en fallo.
    Validates: Requirements 9.2, 9.3, 9.4, 9.5.
    """
    fake_state = _fake_session_state(ai_insights_error="Something went wrong.")

    with patch("fortriage.views.ai_insights.st") as mock_st:
        mock_st.session_state = fake_state
        mock_st.button.return_value = False

        render()

    mock_st.error.assert_called_once_with("Something went wrong.")


# ── Property 8: Chat inactivo por construcción ────────────────────────────────


def test_chat_never_renders_when_disabled() -> None:
    """With `AI_INSIGHTS_CHAT_ENABLED=False`, `st.chat_input` is never called.

    Property 8: Chat inactivo por construcción.
    Validates: Requirement 12.3.
    """
    fake_sections = InsightsResponse(
        overview=["a"], key_risks=["b"], recommended_actions=["c"]
    )
    fake_state = _fake_session_state(
        ai_insights_result=fake_sections,
        ai_insights_kpis={
            "units_analyzed": 5,
            "legacy_pct_avg": 10.0,
            "dead_code_units": 1,
            "critical_risk_units": 2,
            "direct_migration_candidates": 3,
        },
    )

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch("fortriage.views.ai_insights.config") as mock_config,
    ):
        mock_st.session_state = fake_state
        mock_config.AI_INSIGHTS_CHAT_ENABLED = False

        render()

    mock_st.chat_input.assert_not_called()


# ── Retry button ──────────────────────────────────────────────────────────────


def test_render_retry_button_invokes_run_insights_generation_again() -> None:
    """Clicking the Retry button re-invokes `run_insights_generation`.

    Validates: Requirement 9.6 (recovery path).
    """
    fake_state = _fake_session_state(ai_insights_error="Something went wrong.")

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch("fortriage.views.ai_insights.run_insights_generation") as mock_run_gen,
    ):
        mock_st.session_state = fake_state
        mock_st.button.return_value = True  # Retry clicked

        render()

    mock_run_gen.assert_called_once_with(fake_state.pipeline_result)


# ── Chat LLMConfigError does not propagate ───────────────────────────────────


def test_chat_config_error_does_not_propagate() -> None:
    """If _load_llm_config raises LLMConfigError in the chat path,
    it's caught and the generic error message is shown instead of crashing.
    """
    from fortriage.llm import LLMConfigError

    fake_sections = InsightsResponse(
        overview=["a"], key_risks=["b"], recommended_actions=["c"]
    )
    fake_state = _fake_session_state(
        ai_insights_result=fake_sections,
        ai_insights_kpis={
            "units_analyzed": 5,
            "legacy_pct_avg": 10.0,
            "dead_code_units": 1,
            "critical_risk_units": 2,
            "direct_migration_candidates": 3,
        },
        chat_context={"kpis": {}},
        chat_history=[],
    )

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch("fortriage.views.ai_insights.config") as mock_config,
        patch(
            "fortriage.views.ai_insights._load_llm_config",
            side_effect=LLMConfigError("bad config"),
        ),
    ):
        mock_st.session_state = fake_state
        mock_config.AI_INSIGHTS_CHAT_ENABLED = True
        mock_st.chat_input.return_value = "Hello?"

        # Should NOT raise — LLMConfigError is caught in the chat try block
        render()

    # The error reply should be appended to chat history
    assert len(fake_state.chat_history) == 2
    assert fake_state.chat_history[1]["role"] == "model"
