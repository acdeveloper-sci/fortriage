"""Unit tests for sidebar navigation disabling and per-view fallback isolation.

Property 3: Disabled navigation truly blocks access, not just visually
    Validates: Requirements 1.2, 1.4, 1.6

This module covers two layers:

1. ``_render_sidebar_nav``'s button-click semantics in ``fortriage/app.py``:
   real Streamlit guarantees a button rendered with ``disabled=True`` never
   returns ``True`` to the caller (the click is suppressed natively, before
   it ever reaches application code). We cannot re-verify Streamlit's own
   internals here — instead, these tests prove that OUR code threads the
   correct ``disabled`` value into every ``st.button(...)`` call for every
   nav entry under both ``pipeline_result_is_none`` states, and that
   ``current_view`` is only ever updated through a button call that (per
   the mock's enforced simulation of Streamlit's real behavior) actually
   returned ``True``. Combined with Streamlit's documented native
   guarantee, this constitutes the full proof of Property 3 at this layer.

2. Each of Drilldown / Executive Summary / Report Explorer's ``render()``
   gates purely on ``state.pipeline_result is None`` and never reads
   ``state.current_view`` at all. So even in a state where ``current_view``
   already targets that view, the fallback still renders when
   ``pipeline_result`` is ``None`` — proving independence from
   ``current_view``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd

from fortriage.app import (
    _dispatch_current_view,
    _render_last_run_summary,
    _render_sidebar_nav,
)
from fortriage.views import ai_insights, drilldown, executive_summary, report_explorer

# ── Layer 1: _render_sidebar_nav button-click semantics ─────────────────────

_NAV_KEYS = {
    "Overview": "nav_overview",
    "Drill-down": "nav_drilldown",
    "Executive Summary": "nav_executive_summary",
    "AI Insights": "nav_ai_insights",
    "Report Explorer": "nav_report_explorer",
}


def _make_button_side_effect(clicked_label: str):
    """Build an ``st.button`` side effect simulating real Streamlit semantics.

    :param clicked_label: The button label a "user click" targets. Real
        Streamlit NEVER returns ``True`` for a button rendered with
        ``disabled=True`` — the click is suppressed natively before it
        reaches application code. This side effect enforces that same
        guarantee: it returns ``True`` only when the label matches
        *clicked_label* AND the call's ``disabled`` kwarg is falsy;
        otherwise it returns ``False``, regardless of what a "simulated
        click" would otherwise request.
    :return: A callable suitable for ``mock_st.button.side_effect``.
    """

    def _side_effect(label: str, **kwargs: Any) -> bool:
        if kwargs.get("disabled", False):
            return False
        return label == clicked_label

    return _side_effect


def test_disabled_nav_click_never_changes_current_view() -> None:
    """A "click" on a disabled Drill-down button leaves `current_view` unchanged.

    The side effect enforces that `disabled=True` buttons never return
    `True` to the caller, mirroring Streamlit's real, native guarantee.
    This proves `_render_sidebar_nav` correctly threads
    `disabled=pipeline_result_is_none` for Drill-down, since even an
    attempted "click" cannot flip `current_view` while that flag is `True`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("Drill-down")

        _render_sidebar_nav(pipeline_result_is_none=True)

    assert mock_session_state.current_view == "overview"


def test_enabled_nav_click_updates_current_view() -> None:
    """A click on an enabled Drill-down button updates `current_view`.

    With `pipeline_result_is_none=False`, Drill-down's button call passes
    `disabled=False`, so the side effect allows the simulated click to
    return `True`, and the code sets `current_view` to `"drilldown"`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("Drill-down")

        _render_sidebar_nav(pipeline_result_is_none=False)

    assert mock_session_state.current_view == "drilldown"


def test_disabled_kwarg_matches_expected_state_when_pipeline_result_is_none() -> None:
    """Overview is always enabled; every results-dependent view is disabled.

    With `pipeline_result_is_none=True`: Overview -> `disabled=False`,
    Drill-down/Executive Summary/Report Explorer/AI Insights -> `disabled=True`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("__no_click__")

        _render_sidebar_nav(pipeline_result_is_none=True)

    disabled_by_label = {
        call.args[0]: call.kwargs["disabled"] for call in mock_st.button.call_args_list
    }

    assert disabled_by_label == {
        "Overview": False,
        "Drill-down": True,
        "Executive Summary": True,
        "AI Insights": True,
        "Report Explorer": True,
    }


def test_disabled_kwarg_matches_expected_state_when_pipeline_result_present() -> None:
    """With a pipeline result present, every nav entry is enabled.

    AI Insights is gated on `pipeline_result_is_none` just like the other
    three results-dependent views (ai-insights spec) — it is no longer
    permanently disabled.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("__no_click__")

        _render_sidebar_nav(pipeline_result_is_none=False)

    disabled_by_label = {
        call.args[0]: call.kwargs["disabled"] for call in mock_st.button.call_args_list
    }

    assert disabled_by_label == {
        "Overview": False,
        "Drill-down": False,
        "Executive Summary": False,
        "AI Insights": False,
        "Report Explorer": False,
    }


def test_each_button_call_uses_its_documented_key() -> None:
    """Each of the 5 buttons is called with its documented, unique `key`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("__no_click__")

        _render_sidebar_nav(pipeline_result_is_none=True)

    key_by_label = {
        call.args[0]: call.kwargs["key"] for call in mock_st.button.call_args_list
    }

    assert key_by_label == _NAV_KEYS


# ── Layer 2: view-level fallback independence from `current_view` ───────────


def test_drilldown_renders_fallback_when_pipeline_result_none_even_if_current_view_targets_it() -> (
    None
):
    """Drilldown's fallback renders even when `current_view == "drilldown"`.

    Drilldown's `render()` does not read `current_view` at all — it gates
    purely on `pipeline_result is None`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(pipeline_result=None, current_view="drilldown")

    with patch("fortriage.views.drilldown.st") as mock_st:
        mock_st.session_state = mock_session_state

        drilldown.render()

    mock_st.info.assert_called_once()
    mock_st.selectbox.assert_not_called()


def test_executive_summary_renders_fallback_when_pipeline_result_none_even_if_current_view_targets_it() -> (
    None
):
    """Executive Summary's fallback renders even when `current_view` targets it.

    Executive Summary's `render()` does not read `current_view` at all —
    it gates purely on `pipeline_result is None`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(
        pipeline_result=None, current_view="executive_summary"
    )

    with patch("fortriage.views.executive_summary.st") as mock_st:
        mock_st.session_state = mock_session_state

        executive_summary.render()

    mock_st.info.assert_called_once()
    mock_st.columns.assert_not_called()
    mock_st.markdown.assert_not_called()


def test_report_explorer_renders_fallback_when_pipeline_result_none_even_if_current_view_targets_it() -> (
    None
):
    """Report Explorer's fallback renders even when `current_view` targets it.

    Report Explorer's `render()` does not read `current_view` at all — it
    gates purely on `pipeline_result is None`.

    Validates: Requirements 1.2, 1.4, 1.6
    """
    mock_session_state = SimpleNamespace(
        pipeline_result=None, current_view="report_explorer"
    )

    with patch("fortriage.views.report_explorer.st") as mock_st:
        mock_st.session_state = mock_session_state

        report_explorer.render()

    mock_st.info.assert_called_once()
    mock_st.segmented_control.assert_not_called()
    mock_st.dataframe.assert_not_called()


# ── AI Insights nav gating and dispatch (ai-insights spec) ──────────────────


def test_ai_insights_nav_click_leaves_current_view_unchanged_while_disabled() -> None:
    """A "click" on the disabled AI Insights button leaves `current_view`
    unchanged, mirroring the same guarantee already proven for Drill-down.

    Validates: Requirements 1.1, 1.2, 1.3, 1.4.
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("AI Insights")

        _render_sidebar_nav(pipeline_result_is_none=True)

    assert mock_session_state.current_view == "overview"


def test_ai_insights_nav_click_sets_current_view_when_enabled() -> None:
    """Clicking the enabled AI Insights button sets `current_view` to
    `"ai_insights"`.

    Validates: Requirements 1.1, 1.2, 1.3, 1.4.
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("AI Insights")

        _render_sidebar_nav(pipeline_result_is_none=False)

    assert mock_session_state.current_view == "ai_insights"


def test_dispatch_current_view_routes_ai_insights_to_its_render_function() -> None:
    """`_dispatch_current_view` routes `current_view == "ai_insights"` to
    `views.ai_insights.render`.

    `_VIEW_DISPATCH` is a module-level dict built at import time holding a
    direct reference to `ai_insights.render` — patching
    `fortriage.app.ai_insights.render` after that dict already exists would
    not affect the reference it captured, so the dict entry itself is
    patched instead.

    Validates: Requirements 1.1, 1.2, 1.3, 1.4.
    """
    mock_session_state = SimpleNamespace(current_view="ai_insights")
    mock_render = MagicMock()

    with (
        patch("fortriage.app.st") as mock_st,
        patch.dict("fortriage.app._VIEW_DISPATCH", {"ai_insights": mock_render}),
    ):
        mock_st.session_state = mock_session_state

        _dispatch_current_view()

    mock_render.assert_called_once()


def test_ai_insights_renders_fallback_when_pipeline_result_none_even_if_current_view_targets_it() -> (
    None
):
    """AI Insights' fallback renders even when `current_view == "ai_insights"`.

    `views.ai_insights.render()` gates purely on `pipeline_result is None`,
    the same independence-from-`current_view` guarantee already proven for
    Drilldown/Executive Summary/Report Explorer.

    Validates: Requirements 1.1, 1.2, 1.3, 1.4.
    """
    mock_session_state = SimpleNamespace(
        pipeline_result=None, current_view="ai_insights"
    )

    with patch("fortriage.views.ai_insights.st") as mock_st:
        mock_st.session_state = mock_session_state

        ai_insights.render()

    mock_st.info.assert_called_once()
    mock_st.metric.assert_not_called()


# ── "New Analysis" resets AI Insights state (ai-insights spec) ─────────────


def test_new_analysis_button_click_resets_ai_insights_keys() -> None:
    """Clicking "New Analysis" in `_render_last_run_summary` calls
    `state.reset_session_state()`, which resets `ai_insights_result`/
    `ai_insights_error`/`chat_context` (and every other documented key)
    back to their defaults — verified here end-to-end through the real,
    unmocked `reset_session_state()` rather than a mock assertion, so a
    regression in `state.py`'s own reset logic would also be caught.

    Validates: Requirements 2.4, 13.3 (ai-insights spec).
    """
    fake_pipeline_result = MagicMock(name="PipelineResult")
    fake_pipeline_result.prioritization = pd.DataFrame(
        {"File": ["a.f90"], "Unit": ["U1"]}
    )

    # `_render_last_run_summary` uses attribute access (`st.session_state.x`)
    # while `state.reset_session_state()` uses item access
    # (`st.session_state[key] = value`) — a plain dict-backed fake exposing
    # both is needed here, since this test exercises the real (unmocked)
    # `reset_session_state()` through both access styles.
    class _DictWithAttrAccess(dict):
        def __getattr__(self, name: str) -> object:
            return self[name]

        def __setattr__(self, name: str, value: object) -> None:
            self[name] = value

    fake_session_state = _DictWithAttrAccess(
        last_run_completed_at=None,
        ai_insights_result=MagicMock(name="StaleSections"),
        ai_insights_kpis={"units_analyzed": 42},
        ai_insights_error="Stale error.",
        chat_context={"kpis": {}},
        chat_history=[{"role": "user", "text": "Old question?"}],
    )

    with (
        patch("fortriage.app.st") as mock_st,
        # `state.reset_session_state()` reads/writes `fortriage.state.st`
        # (a separate module reference from `fortriage.app.st`) — both must
        # point at the same fake session_state for the reset to actually
        # land on the object this test inspects.
        patch("fortriage.state.st") as mock_state_st,
    ):
        mock_st.session_state = fake_session_state
        mock_state_st.session_state = fake_session_state
        mock_st.button.return_value = True

        _render_last_run_summary(fake_pipeline_result)

    assert fake_session_state["ai_insights_result"] is None
    assert fake_session_state["ai_insights_kpis"] is None
    assert fake_session_state["ai_insights_error"] is None
    assert fake_session_state["chat_context"] is None
    assert fake_session_state["chat_history"] == []


# ── Sidebar nav rerun guard tests ────────────────────────────────────────────


def test_nav_click_triggers_rerun_when_changing_view() -> None:
    """Clicking a nav button that differs from `current_view` triggers
    `st.rerun()` to immediately refresh the sidebar active indicator.
    """
    mock_session_state = SimpleNamespace(current_view="overview")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("Drill-down")

        _render_sidebar_nav(pipeline_result_is_none=False)

    assert mock_session_state.current_view == "drilldown"
    mock_st.rerun.assert_called()


def test_nav_click_skips_rerun_when_already_on_same_view() -> None:
    """Clicking a nav button that matches `current_view` does NOT trigger
    `st.rerun()`, avoiding an unnecessary script rerun.
    """
    mock_session_state = SimpleNamespace(current_view="drilldown")

    with patch("fortriage.app.st") as mock_st:
        mock_st.session_state = mock_session_state
        mock_st.button.side_effect = _make_button_side_effect("Drill-down")

        _render_sidebar_nav(pipeline_result_is_none=False)

    # current_view unchanged — already there
    assert mock_session_state.current_view == "drilldown"
    mock_st.rerun.assert_not_called()
