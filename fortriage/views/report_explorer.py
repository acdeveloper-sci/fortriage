"""Report Explorer view: segmented-control tab dispatch over extra reports.

This module owns the Report Explorer tab of the dashboard. In the empty
state (``state.pipeline_result is None``) it renders a fallback message. In
the results state, it renders a three-option segmented control (Migration
Strategy / Common Coupling / Clones) that reads and writes
``state.report_explorer_tab`` — as groundwork for the per-tab table
rendering added by later tasks.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

_TAB_OPTIONS: dict[str, str] = {
    "Migration Strategy": "migration_strategy",
    "Common Coupling": "common_coupling",
    "Clones": "clones",
}
"""Display label -> internal tab key stored in `state.report_explorer_tab`.

Keys match `state.py`'s documented default (`"migration_strategy"`)
exactly.
"""

_MIGRATION_STRATEGY_COLUMNS: list[str] = [
    "Priority_Num",
    "Strategy",
    "File",
    "Unit",
    "Type",
    "ICM",
    "IVC",
    "Pct_Calc",
    "Pct_Control",
    "Pct_Legacy",
    "Fan_In",
    "Fan_Out",
    "Reachability_Status",
    "Explanation",
]
"""Verified columns (14) for `report_migration_strategy.csv`."""

_COMMON_COUPLING_COLUMNS: list[str] = [
    "Block",
    "N_Units",
    "N_Files",
    "Risk",
    "Units",
    "Files",
]
"""Verified columns (6) for `common_coupling.csv`."""

_CLONES_COLUMNS: list[str] = [
    "Unit",
    "Type",
    "File_A",
    "File_B",
    "SLOC_A",
    "SLOC_B",
    "Similarity_Pct",
    "Status",
]
"""Verified columns (8) for `report_clones.csv`."""


def render() -> None:
    """Dispatch to the empty-state fallback or the segmented-control flow."""
    if st.session_state.pipeline_result is None:
        st.info("Run an analysis from the Overview tab to see additional reports.")
        return

    st.title("Report Explorer")
    st.caption("Additional reports produced by the analysis run.")

    _render_tab_control()

    result = st.session_state.pipeline_result
    tab = st.session_state.report_explorer_tab
    if tab == "migration_strategy":
        _render_migration_strategy_table(result.migration_strategy)
    elif tab == "common_coupling":
        _render_common_coupling_table(result.common_coupling)
    elif tab == "clones":
        _render_clones_table(result.clones)


# ── Private helpers ──────────────────────────────────────────────────────────


def _resolve_current_label(current_tab: str) -> str:
    """Find the display label whose value matches *current_tab*.

    :param current_tab: The current value of `state.report_explorer_tab`.
    :return: The label from `_TAB_OPTIONS` matching *current_tab*, or the
        first label when no match exists (defensive against stale state).
    """
    for label, tab_key in _TAB_OPTIONS.items():
        if tab_key == current_tab:
            return label
    return next(iter(_TAB_OPTIONS))


def _render_tab_control() -> None:
    """Render the segmented control and write the selection back to state.

    Reads `state.report_explorer_tab` to determine the widget's default,
    then resolves the selected label back to its internal key and writes
    it to `state.report_explorer_tab` so it persists across reruns.
    """
    current_label = _resolve_current_label(st.session_state.report_explorer_tab)

    # An explicit `key=` avoids the widget-identity/session-state race that
    # otherwise requires the user to click twice for a tab switch to take
    # effect — see the identical fix and rationale in
    # `views/overview.py::_render_filter_widgets`.
    #
    # `required=True` is essential here: `st.segmented_control`'s default
    # (`required=False`) treats a click on the *already-selected* segment
    # as a deselect, returning `None` — which crashed this lookup with
    # `KeyError: None`. A "no tab selected" state makes no sense for this
    # control (some report must always be showing), so re-clicking the
    # active tab must simply keep it selected instead of clearing it.
    selected_label = st.segmented_control(
        "View",
        options=list(_TAB_OPTIONS.keys()),
        default=current_label,
        required=True,
        key="report_explorer_segmented_control",
    )

    st.session_state.report_explorer_tab = _TAB_OPTIONS[selected_label]


def _render_migration_strategy_table(migration_strategy: pd.DataFrame) -> None:
    """Render the Migration Strategy report, column-restricted only.

    Rows are rendered exactly as received from `PipelineResult.migration_strategy`
    (already sorted by `Priority_Num`, i.e. file order) — no sorting, grouping,
    or aggregation is performed here.

    :param migration_strategy: The `report_migration_strategy.csv` DataFrame.
    """
    st.dataframe(
        migration_strategy[_MIGRATION_STRATEGY_COLUMNS], use_container_width=True
    )


def _render_common_coupling_table(common_coupling: pd.DataFrame) -> None:
    """Render the Common Coupling report, restricted to its verified columns.

    :param common_coupling: The `common_coupling.csv` DataFrame.
    """
    st.dataframe(common_coupling[_COMMON_COUPLING_COLUMNS], use_container_width=True)


def _render_clones_table(clones: pd.DataFrame) -> None:
    """Render the Clones report, restricted to its verified columns.

    :param clones: The `report_clones.csv` DataFrame.
    """
    st.dataframe(clones[_CLONES_COLUMNS], use_container_width=True)
