"""Streamlit application entry point for ForTriage.

This module is the top-level router: it owns page configuration and the
persistent sidebar navigation, and dispatches to one of the curated view
modules (``views/overview.py``, ``views/drilldown.py``,
``views/executive_summary.py``, ``views/report_explorer.py``) based on
``session_state.current_view``. It never renders view content itself.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

import streamlit as st

from fortriage import state
from fortriage.theme import inject_css
from fortriage.views import (
    ai_insights,
    drilldown,
    executive_summary,
    overview,
    report_explorer,
)

if TYPE_CHECKING:
    from fortriage.pipeline import PipelineResult

_VIEW_DISPATCH: dict[str, Callable[[], None]] = {
    "overview": overview.render,
    "drilldown": drilldown.render,
    "executive_summary": executive_summary.render,
    "report_explorer": report_explorer.render,
    "ai_insights": ai_insights.render,
}
"""Maps ``current_view`` values to their view module's ``render`` function."""


def main() -> None:
    """Application main — called by the top-level ``streamlit_app.py`` runner."""
    st.set_page_config(page_title="ForTriage", layout="wide")
    state.init_session_state()
    inject_css()

    pipeline_result = st.session_state.pipeline_result
    _render_sidebar_nav(pipeline_result is None)
    if pipeline_result is not None:
        _render_last_run_summary(pipeline_result)
    _render_sidebar_footer()

    _dispatch_current_view()


# ── Private helpers ──────────────────────────────────────────────────────────


def _render_sidebar_nav(pipeline_result_is_none: bool) -> None:
    """Render the persistent sidebar title and navigation buttons.

    Drill-down, Executive Summary, Report Explorer, and AI Insights are
    all disabled while ``pipeline_result_is_none`` is ``True``. Clicking
    an enabled entry sets ``current_view`` to the corresponding view key.
    """
    with st.sidebar:
        st.title("ForTriage")
        st.markdown(
            '<span style="color:#E8874A; font-size:0.85em; '
            'font-weight:600;">FORTRAN LEGACY TRIAGE</span>',
            unsafe_allow_html=True,
        )

        current = st.session_state.current_view

        if st.button(
            "Overview",
            disabled=False,
            key="nav_overview",
            width="stretch",
            type="primary" if current == "overview" else "secondary",
        ):
            if current != "overview":
                st.session_state.current_view = "overview"
                st.rerun()

        if st.button(
            "Drill-down",
            disabled=pipeline_result_is_none,
            key="nav_drilldown",
            width="stretch",
            type="primary" if current == "drilldown" else "secondary",
        ):
            if current != "drilldown":
                st.session_state.current_view = "drilldown"
                st.rerun()

        if st.button(
            "Executive Summary",
            disabled=pipeline_result_is_none,
            key="nav_executive_summary",
            width="stretch",
            type="primary" if current == "executive_summary" else "secondary",
        ):
            if current != "executive_summary":
                st.session_state.current_view = "executive_summary"
                st.rerun()

        if st.button(
            "AI Insights",
            disabled=pipeline_result_is_none,
            key="nav_ai_insights",
            width="stretch",
            type="primary" if current == "ai_insights" else "secondary",
        ):
            if current != "ai_insights":
                st.session_state.current_view = "ai_insights"
                st.rerun()

        if st.button(
            "Report Explorer",
            disabled=pipeline_result_is_none,
            key="nav_report_explorer",
            width="stretch",
            type="primary" if current == "report_explorer" else "secondary",
        ):
            if current != "report_explorer":
                st.session_state.current_view = "report_explorer"
                st.rerun()


def _dispatch_current_view() -> None:
    """Render the view module matching ``session_state.current_view``.

    Falls back to Overview if ``current_view`` somehow holds an unrecognized
    value — defensive against manual `session_state` tampering, since
    `state.py`'s default and the nav buttons only ever set valid keys.
    """
    render = _VIEW_DISPATCH.get(st.session_state.current_view, overview.render)
    render()


def _render_last_run_summary(pipeline_result: PipelineResult) -> None:
    """Render the sidebar's "LAST RUN" block and the "New Analysis" button.

    Displays the "LAST RUN" label, the file/unit counts formatted as
    ``"{file_count} files · {unit_count} units"``, and the run completion
    timestamp formatted as ``YYYY-MM-DD HH:MM:SS``. Clicking "New Analysis"
    resets every ``session_state`` key to its documented default.

    :param pipeline_result: The current run's result, used to compute the
        file and unit counts. Callers must only invoke this while
        ``pipeline_result`` is not ``None``.
    """
    prioritization = pipeline_result.prioritization
    file_count = prioritization["File"].nunique()
    unit_count = len(prioritization)

    completed_at = st.session_state.last_run_completed_at
    timestamp = completed_at.strftime("%Y-%m-%d %H:%M:%S") if completed_at else "—"

    with st.sidebar:
        st.divider()
        st.caption("LAST RUN")
        st.write(f"{file_count} files · {unit_count} units")
        st.caption(timestamp)

        if st.button("New Analysis", key="new_analysis", width="stretch"):
            state.reset_session_state()
            st.rerun()


def _render_sidebar_footer() -> None:
    """Render the sidebar attribution block: developer, tooling, and links.

    Always rendered, regardless of ``pipeline_result`` state — separated
    from the nav buttons above it by a divider so it reads as a distinct,
    persistent footer rather than another nav entry.
    """
    with st.sidebar:
        st.divider()
        st.caption("Developer: Adolfo J. Cardozo S. (acardozos@acscicomp.com)")
        st.caption("Created with: Kiro")
        st.caption("Built on Forti4D, an open-source Fortran audit tool.")
        st.caption(
            "[ForTriage repo](https://github.com/acdeveloper-sci/fortriage) · "
            "[Forti4D repo](https://github.com/acdeveloper-sci/forti4d)"
        )


if __name__ == "__main__":
    main()
