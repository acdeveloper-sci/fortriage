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

from fortriage.gemini_client import LLMError
from fortriage.insights_context import InsightsParseError, InsightsSections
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
        "chat_context": None,
        "chat_history": [],
    }
    base.update(overrides)
    return SimpleNamespace(**base)


_FAKE_SECTIONS = InsightsSections(
    overview=["Overview sentence."],
    key_risks=["A risk."],
    recommended_actions=["An action."],
)
_FAKE_CONTEXT = {"kpis": {"units_analyzed": 10}}


# ── Property 1: Atomicidad del resultado ────────────────────────────────────


def test_run_insights_generation_success_sets_result_not_error() -> None:
    """On success, `ai_insights_result` is set and `ai_insights_error` stays
    `None` — exactly one of the two is non-`None`.

    Property 1: Atomicidad del resultado.
    Validates: Requirement 9.6.
    """
    fake_state = _fake_session_state()

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.insights_context.build_insights_context",
            return_value=_FAKE_CONTEXT,
        ),
        patch(
            "fortriage.views.ai_insights.gemini_client.generate_insights",
            return_value='{"overview": ["a"], "key_risks": ["b"], "recommended_actions": ["c"]}',
        ),
        patch(
            "fortriage.views.ai_insights.insights_context.parse_insights_response",
            return_value=_FAKE_SECTIONS,
        ),
        patch(
            "fortriage.views.ai_insights.insights_context.build_chat_context",
            return_value={"kpis": {}},
        ),
    ):
        mock_st.session_state = fake_state
        mock_st.secrets = MagicMock(get=MagicMock(return_value="fake-key"))

        run_insights_generation(fake_state.pipeline_result)

    assert fake_state.ai_insights_result is _FAKE_SECTIONS
    assert fake_state.ai_insights_error is None
    assert (fake_state.ai_insights_result is not None) != (
        fake_state.ai_insights_error is not None
    )


def test_run_insights_generation_llm_error_sets_error_not_result() -> None:
    """On `LLMError`, `ai_insights_error` is set and `ai_insights_result`/
    `ai_insights_kpis` are cleared — exactly one of the two is non-`None`.

    Property 1: Atomicidad del resultado.
    Validates: Requirement 9.6.
    """
    fake_state = _fake_session_state(ai_insights_result=MagicMock(name="StaleSections"))

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.insights_context.build_insights_context",
            return_value=_FAKE_CONTEXT,
        ),
        patch(
            "fortriage.views.ai_insights.gemini_client.generate_insights",
            side_effect=LLMError("Failed to generate AI Insights."),
        ),
    ):
        mock_st.session_state = fake_state
        mock_st.secrets = MagicMock(get=MagicMock(return_value="fake-key"))

        run_insights_generation(fake_state.pipeline_result)

    assert fake_state.ai_insights_result is None
    assert fake_state.ai_insights_kpis is None
    assert fake_state.ai_insights_error is not None
    assert (fake_state.ai_insights_result is not None) != (
        fake_state.ai_insights_error is not None
    )


def test_run_insights_generation_parse_error_sets_error_not_result() -> None:
    """On `InsightsParseError` (malformed LLM response), `ai_insights_error`
    is set and `ai_insights_result`/`ai_insights_kpis` are cleared.

    Property 1: Atomicidad del resultado.
    Validates: Requirement 9.6.
    """
    fake_state = _fake_session_state()

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.insights_context.build_insights_context",
            return_value=_FAKE_CONTEXT,
        ),
        patch(
            "fortriage.views.ai_insights.gemini_client.generate_insights",
            return_value="not valid json",
        ),
        patch(
            "fortriage.views.ai_insights.insights_context.parse_insights_response",
            side_effect=InsightsParseError("Malformed insights response"),
        ),
    ):
        mock_st.session_state = fake_state
        mock_st.secrets = MagicMock(get=MagicMock(return_value="fake-key"))

        run_insights_generation(fake_state.pipeline_result)

    assert fake_state.ai_insights_result is None
    assert fake_state.ai_insights_kpis is None
    assert fake_state.ai_insights_error is not None
    assert (fake_state.ai_insights_result is not None) != (
        fake_state.ai_insights_error is not None
    )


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
    # KPI/section rendering never happens: st.metric (used by the KPI row)
    # and st.subheader (used by the 3 sections) are never invoked.
    mock_st.metric.assert_not_called()
    mock_st.subheader.assert_not_called()


def test_render_retry_button_invokes_run_insights_generation_again() -> None:
    """Clicking the "Retry" control invokes `run_insights_generation` again
    for the current `pipeline_result`.

    Property 9 (recovery path).
    Validates: Requirement 9.5.
    """
    fake_state = _fake_session_state(ai_insights_error="Something went wrong.")

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch(
            "fortriage.views.ai_insights.run_insights_generation"
        ) as mock_run_generation,
    ):
        mock_st.session_state = fake_state
        mock_st.button.return_value = True

        render()

    mock_run_generation.assert_called_once_with(fake_state.pipeline_result)
    mock_st.rerun.assert_called_once()


# ── Property 8: Chat inactivo por construcción ──────────────────────────────


def test_render_never_calls_chat_widgets_when_chat_disabled() -> None:
    """With `config.AI_INSIGHTS_CHAT_ENABLED = False`, `render()` completes
    without invoking `st.chat_input`/`st.chat_message` at all.

    Property 8: Chat inactivo por construcción.
    Validates: Requirement 12.3.
    """
    fake_state = _fake_session_state(
        ai_insights_result=_FAKE_SECTIONS,
        ai_insights_kpis={
            "units_analyzed": 10,
            "legacy_pct_avg": 25.0,
            "dead_code_units": 1,
            "critical_risk_units": 2,
            "direct_migration_candidates": 3,
        },
    )

    with (
        patch("fortriage.views.ai_insights.st") as mock_st,
        patch("fortriage.views.ai_insights.config.AI_INSIGHTS_CHAT_ENABLED", False),
    ):
        mock_st.session_state = fake_state
        mock_st.columns.return_value = [MagicMock() for _ in range(5)]

        render()

    mock_st.chat_input.assert_not_called()
    mock_st.chat_message.assert_not_called()
