"""Overview view: empty-state upload flow and results-state summary.

This module owns the Overview tab of the dashboard. In the empty state
(``state.pipeline_result is None``) it renders the three upload mechanisms
(direct multi-file, zip, folder picker), merges them via
:func:`fortriage.uploads.merge_upload_sources`, and drives the "Run
analysis" flow against :func:`fortriage.pipeline.run_pipeline`. In the
results state, it renders the summary header, tier cards, charts, and the
filterable results table.
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from fortriage import uploads
from fortriage.components import folder_picker
from fortriage.components.charts import cc_fanin_scatter_chart, tier_distribution_chart
from fortriage.components.unit_modal import open_unit_modal
from fortriage.config import ALLOWED_EXTENSIONS, TIER_ORDER
from fortriage.pipeline import PipelineError, PipelineResult, run_pipeline

TABLE_COLUMNS: list[str] = [
    "Priority",
    "Score",
    "File",
    "Unit",
    "Type",
    "CC",
    "Fan_In",
    "Pct_Legacy",
    "Reachability_Status",
    "Clone_Status",
    "Strategy",
]
"""The eleven verified `report_prioritization.csv` columns rendered by the
Overview table, in display order."""


def render() -> None:
    """Dispatch to the empty-state upload flow or the results-state summary."""
    if st.session_state.pipeline_result is None:
        _render_empty()
    else:
        _render_results(st.session_state.pipeline_result)


# ── Private helpers ──────────────────────────────────────────────────────────


def _render_empty() -> None:
    """Render the upload mechanisms, staged-file chips, and Run analysis button."""
    st.title("Overview")
    st.caption("Upload Fortran source files to begin analysis.")

    direct_files = st.file_uploader(
        "Upload Fortran source files",
        type=[ext.lstrip(".") for ext in ALLOWED_EXTENSIONS],
        accept_multiple_files=True,
    )
    zip_file = st.file_uploader("Or upload a .zip archive", type=["zip"])
    folder_files = folder_picker.render()

    staged_files = uploads.merge_upload_sources(
        direct_files,
        zip_file,
        folder_files,
        st.session_state.excluded_filenames,
    )

    _render_staged_file_chips(staged_files)

    if st.button("Run analysis", disabled=st.session_state.analysis_in_progress):
        _run_analysis(staged_files)


def _render_staged_file_chips(staged_files: list) -> None:
    """Render each staged file as a removable chip.

    Clicking a chip's "×" button adds its name to
    ``state.excluded_filenames`` and reruns so it drops out of the next
    merge.
    """
    if not staged_files:
        return

    for staged_file in staged_files:
        chip_col, remove_col = st.columns([8, 1])
        chip_col.write(staged_file.name)
        if remove_col.button("×", key=f"remove_{staged_file.name}"):
            st.session_state.excluded_filenames.add(staged_file.name)
            st.rerun()


def _run_analysis(staged_files: list) -> None:
    """Write staged files to a temp dir, invoke the pipeline, and store results.

    Sets ``state.analysis_in_progress`` to ``True`` before invoking
    :func:`run_pipeline` and unconditionally back to ``False`` in a
    ``finally`` block, so the flag is cleared on every exit path (success,
    ``PipelineError``, or ``FileNotFoundError``).
    """
    st.session_state.analysis_in_progress = True

    try:
        with tempfile.TemporaryDirectory(prefix="fortriage_upload_") as upload_dir:
            upload_path = Path(upload_dir)

            for staged_file in staged_files:
                dest = upload_path / staged_file.name
                dest.write_bytes(staged_file.getbuffer())

            with st.spinner("Running analysis..."):
                try:
                    result = run_pipeline(upload_path)
                except PipelineError as exc:
                    st.error(f"Pipeline failed:\n```\n{exc}\n```")
                    return
                except FileNotFoundError as exc:
                    st.error(f"Missing expected output: {exc}")
                    return

        st.session_state.pipeline_result = result
        st.session_state.last_run_completed_at = datetime.now()
        st.session_state.run_id = _generate_run_id()
    finally:
        st.session_state.analysis_in_progress = False

    st.rerun()


def _generate_run_id() -> str:
    """Generate a short, human-readable run identifier, e.g. ``run_0417``."""
    return datetime.now().strftime("run_%H%M")


def _render_results(result: PipelineResult) -> None:
    """Render the results-state header, tier summary cards, and charts.

    :param result: The completed pipeline result for the current run.
    """
    header_col, run_id_col = st.columns([4, 1])
    header_col.title("Overview")
    run_id_col.write("")
    run_id_col.caption(st.session_state.run_id)

    prioritization = result.prioritization
    unit_count = len(prioritization)
    file_count = prioritization["File"].nunique()
    st.caption(
        f"Prioritized triage across {unit_count} units from {file_count} source files."
    )

    _render_tier_cards(prioritization, unit_count)

    st.altair_chart(tier_distribution_chart(prioritization), use_container_width=True)

    st.altair_chart(cc_fanin_scatter_chart(prioritization), use_container_width=True)
    st.caption("bubble size = Pct_Legacy")

    _render_table(prioritization)


def _render_tier_cards(prioritization: pd.DataFrame, unit_count: int) -> None:
    """Render one summary card per tier with its unit count and % share.

    :param prioritization: The complete, unfiltered prioritization DataFrame
        for the current run.
    :param unit_count: Total number of units in *prioritization*, used as
        the denominator for each tier's percentage share.
    """
    tier_cols = st.columns(len(TIER_ORDER))
    for tier, col in zip(TIER_ORDER, tier_cols, strict=True):
        tier_count = int((prioritization["Priority"] == tier).sum())
        tier_pct = (tier_count / unit_count * 100) if unit_count > 0 else 0.0
        col.metric(label=tier, value=tier_count)
        col.caption(f"{tier_pct:.1f}% of units")


def _render_filter_widgets(prioritization: pd.DataFrame) -> tuple[str, str, str]:
    """Render the search/type/tier filter widgets for the results table.

    Reads current values from ``state.overview_filters`` as widget
    defaults, then writes each widget's return value back into
    ``state.overview_filters`` so filter state persists across reruns.

    :param prioritization: The complete, unfiltered prioritization
        DataFrame for the current run, used to derive the set of `Type`
        options actually present in this run's data.
    :return: The ``(search, type_filter, tier_filter)`` tuple of current
        widget values.
    """
    filters = st.session_state.overview_filters

    search_col, type_col, tier_col = st.columns(3)

    search = search_col.text_input("Search", value=filters["search"])

    type_options = ["ALL", *sorted(prioritization["Type"].unique())]
    type_index = (
        type_options.index(filters["type"]) if filters["type"] in type_options else 0
    )
    type_filter = type_col.selectbox("Type", options=type_options, index=type_index)

    tier_options = ["ALL", *TIER_ORDER]
    tier_index = (
        tier_options.index(filters["tier"]) if filters["tier"] in tier_options else 0
    )
    tier_filter = tier_col.selectbox("Tier", options=tier_options, index=tier_index)

    st.session_state.overview_filters = {
        "search": search,
        "type": type_filter,
        "tier": tier_filter,
    }

    return search, type_filter, tier_filter


def _filter_table(
    prioritization: pd.DataFrame, search: str, type_filter: str, tier_filter: str
) -> pd.DataFrame:
    """Apply the search, type, and tier filters as an AND (intersection).

    :param prioritization: The complete, unfiltered prioritization
        DataFrame for the current run. Never mutated; a new, filtered
        DataFrame is returned.
    :param search: Case-insensitive substring to match against `Unit` or
        `File`. An empty string matches every row.
    :param type_filter: Exact `Type` value to match, or ``"ALL"`` to skip
        this predicate.
    :param tier_filter: Exact `Priority` value to match, or ``"ALL"`` to
        skip this predicate.
    :return: A new DataFrame containing only rows satisfying all three
        predicates simultaneously.
    """
    mask = pd.Series(True, index=prioritization.index)

    if search:
        search_lower = search.lower()
        mask &= prioritization["Unit"].str.lower().str.contains(
            search_lower, regex=False
        ) | prioritization["File"].str.lower().str.contains(search_lower, regex=False)

    if type_filter != "ALL":
        mask &= prioritization["Type"] == type_filter

    if tier_filter != "ALL":
        mask &= prioritization["Priority"] == tier_filter

    return prioritization[mask]


def _render_table(prioritization: pd.DataFrame) -> None:
    """Render the filter widgets, "Showing X of Y" indicator, and table.

    :param prioritization: The complete, unfiltered prioritization
        DataFrame for the current run. Filtering here produces a
        separate DataFrame used only by this table — it is never reused
        for chart rendering.
    """
    search, type_filter, tier_filter = _render_filter_widgets(prioritization)
    filtered_df = _filter_table(prioritization, search, type_filter, tier_filter)

    st.caption(f"Showing {len(filtered_df)} of {len(prioritization)}")

    event = st.dataframe(
        filtered_df[TABLE_COLUMNS],
        use_container_width=True,
        on_select="rerun",
        selection_mode="single-row",
    )

    _handle_row_selection(event, filtered_df)


def _handle_row_selection(event: object, filtered_df: pd.DataFrame) -> None:
    """Open Unit_Modal for the row selected in ``event``, if any.

    A no-op when no row is selected (the common case), so the table's
    rendering and filtering are never affected by row-click handling.

    :param event: The selection-state object returned by ``st.dataframe``
        when ``on_select="rerun"``.
    :param filtered_df: The currently-displayed, filtered DataFrame the
        selection index is relative to.
    """
    selected_rows = getattr(event, "selection", {}).get("rows", [])
    if not selected_rows:
        return

    row = filtered_df.iloc[selected_rows[0]]
    open_unit_modal(file=row["File"], unit=row["Unit"])
