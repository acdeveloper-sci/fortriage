"""Unit-detail preview dialog for the Overview table's row-click flow.

Used by ``views/overview.py`` to preview a single unit's key metrics from
``report_prioritization.csv`` before handing off to Drilldown. Reuses the
badge renderers from ``components/badges.py`` rather than reimplementing
tier/reachability pill rendering here.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from fortriage.components.badges import render_reachability_badge, render_tier_badge


@st.dialog("Unit detail")
def open_unit_modal(file: str, unit: str) -> None:
    """Preview the single ``report_prioritization.csv`` row for ``(file, unit)``.

    Renders a header (``Unit``, ``File``, ``Type``, tier badge), a metric
    grid (``Score``, ``CC``, ``Fan_In``, ``Pct_Legacy``,
    ``Reachability_Status``, ``Clone_Status``, ``Strategy``), and a footer
    with "Close" and "Open full drill-down ->" actions.

    :param file: The ``File`` value of the target unit (part of the
        ``(File, Unit)`` cross-reference key).
    :param unit: The ``Unit`` value of the target unit.
    """
    pipeline_result = st.session_state.get("pipeline_result")
    if pipeline_result is None:
        st.write("No analysis results available.")
        return

    prioritization: pd.DataFrame = pipeline_result.prioritization
    match = prioritization[
        (prioritization["File"] == file) & (prioritization["Unit"] == unit)
    ]

    if match.empty:
        st.write("No data found for this unit.")
        return

    row = match.iloc[0]

    # ── Header ────────────────────────────────────────────────────────────
    header_col, badge_col = st.columns([4, 1])
    with header_col:
        st.subheader(row["Unit"])
        st.caption(f"{row['File']} · {row['Type']}")
    with badge_col:
        render_tier_badge(row["Priority"])

    st.divider()

    # ── Grid ──────────────────────────────────────────────────────────────
    row1 = st.columns(3)
    row1[0].metric("Score", row["Score"])
    row1[1].metric("CC", row["CC"])
    row1[2].metric("Fan_In", row["Fan_In"])

    row2 = st.columns(3)
    row2[0].metric("Pct_Legacy", row["Pct_Legacy"])
    with row2[1]:
        st.caption("Reachability_Status")
        render_reachability_badge(row["Reachability_Status"])
    row2[2].write(f"**Clone_Status**\n\n{row['Clone_Status']}")

    st.write(f"**Strategy**\n\n{row['Strategy']}")

    st.divider()

    # ── Footer ────────────────────────────────────────────────────────────
    close_col, drilldown_col = st.columns(2)
    with close_col:
        if st.button("Close", use_container_width=True):
            # `st.dataframe(..., on_select="rerun")` persists its row
            # selection across reruns until the widget itself is
            # recreated with a new key. Without this, the rerun triggered
            # by "Close" re-renders the Overview table with the SAME row
            # still selected, which immediately reopens this same dialog —
            # making "Close" appear to do nothing. Bumping the reset token
            # (consumed as part of the table's `key=` in
            # `views/overview.py::_render_table`) forces a fresh,
            # selection-less table widget on the next render.
            st.session_state.overview_table_reset_token += 1
            st.rerun()
    with drilldown_col:
        if st.button(
            "Open full drill-down ->",
            use_container_width=True,
            type="primary",
        ):
            st.session_state.selected_unit = (file, unit)
            st.session_state.current_view = "drilldown"
            st.rerun()
