"""Overview view: empty-state upload flow and results-state summary.

This module owns the Overview tab of the dashboard. In the empty state
(``state.pipeline_result is None``) it renders the two upload mechanisms
(direct multi-file, zip), merges them via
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
from fortriage.components.charts import cc_fanin_scatter_chart, tier_distribution_chart
from fortriage.components.unit_modal import open_unit_modal
from fortriage.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_MB, TIER_ORDER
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
    header_col, clear_col = st.columns([5, 1])
    with header_col:
        st.title("Overview")
        st.caption("Upload Fortran source files to begin analysis.")
    with clear_col:
        st.write("")
        if st.button(
            "🗑️ Limpiar todo",
            key="clear_all_uploads",
            use_container_width=True,
        ):
            _reset_upload_area()
            st.rerun()

    # Both uploaders' `key=` includes `uploader_reset_token`. Streamlit's
    # native file_uploader has no API to remove a single file from its own
    # internal state (confirmed: `deserialize()` only reads back whatever
    # the browser reports as the widget's *entire* current selection) — the
    # only way to clear it is to recreate the widget under a new key. This
    # keeps the upload area visually in sync with the staged-file list
    # whenever "Limpiar todo" is used.
    reset_token = st.session_state.uploader_reset_token
    direct_files = st.file_uploader(
        "Upload Fortran source files",
        type=[ext.lstrip(".") for ext in ALLOWED_EXTENSIONS],
        accept_multiple_files=True,
        key=f"direct_uploader_{reset_token}",
    )
    zip_file = st.file_uploader(
        "Or upload a .zip archive",
        type=["zip"],
        key=f"zip_uploader_{reset_token}",
    )

    _sync_excluded_filenames_with_zip_identity(zip_file)

    staged_files = uploads.merge_upload_sources(
        direct_files,
        zip_file,
        st.session_state.excluded_filenames,
    )

    _render_rejected_direct_duplicates_warning(direct_files)
    _render_oversized_entries_warning(zip_file)
    _render_duplicate_basename_warning(staged_files)
    _render_staged_file_chips(staged_files)

    if st.button("Run analysis", disabled=st.session_state.analysis_in_progress):
        if not staged_files:
            st.error("No se ha cargado ningún archivo para analizar.")
        else:
            _run_analysis(staged_files)


def _reset_upload_area() -> None:
    """Clear both uploaders and every upload-related exclusion/identity key.

    Wired to the explicit "Limpiar todo" button — the deliberate, visible
    counterpart to the removed per-chip resets: recreates both
    `file_uploader` widgets empty (via the reset token, since neither
    supports removing files from its own state) and clears
    `excluded_filenames`/`last_zip_identity` so nothing stale carries over.
    """
    st.session_state.uploader_reset_token += 1
    st.session_state.excluded_filenames = set()
    st.session_state.last_zip_identity = None


def _sync_excluded_filenames_with_zip_identity(zip_file) -> None:
    """Clear `excluded_filenames` when the uploaded zip's identity changes.

    `excluded_filenames` is now populated only by zip-sourced chips' "×"
    (direct-mechanism chips no longer have one — see
    `_render_staged_file_chips`). If the user removes the zip, replaces it
    with a different one, or re-uploads it after removing it, any
    exclusions from the *previous* zip no longer make sense to keep — they
    would otherwise silently persist and could exclude a same-named file
    in an unrelated future zip. Also clears when the zip disappears
    (`zip_file is None`) after having previously been present.

    :param zip_file: The currently uploaded zip file object, or ``None``.
    """
    current_identity = uploads.compute_zip_identity(zip_file)
    if current_identity != st.session_state.last_zip_identity:
        st.session_state.excluded_filenames = set()
    st.session_state.last_zip_identity = current_identity


def _render_rejected_direct_duplicates_warning(direct_files: list) -> None:
    """Warn when a direct-mechanism file is rejected for repeating a name.

    Direct multi-file selections carry no source path (unlike zip
    entries), so a second file sharing a name with an already-selected
    direct file cannot be distinguished or preserved — it is rejected
    rather than silently dropped without explanation. The earliest
    selection is kept.

    :param direct_files: Whatever ``st.file_uploader(accept_multiple_files=True)``
        returned for the direct mechanism.
    """
    rejected = uploads.find_duplicate_direct_filenames(direct_files)
    if not rejected:
        return

    st.warning(
        "Could not add "
        + ", ".join(rejected)
        + ": a file with that name was already selected directly, and "
        "individually selected files carry no folder path to tell them "
        "apart. The first one you added was kept; rename the file or use "
        "the .zip mechanism to upload files with duplicate names."
    )


def _render_oversized_entries_warning(zip_file) -> None:
    """Show a single aggregate warning listing zip entries skipped for size.

    Requirement 3.6: entries exceeding ``MAX_FILE_SIZE_MB`` are excluded
    from staging (already enforced by :func:`uploads.extract_zip_entries`);
    this renders the user-facing notice naming which entries were skipped
    and why, which the exclusion logic alone does not surface.

    :param zip_file: The currently uploaded zip file object, or ``None``.
    """
    oversized = uploads.find_oversized_zip_entries(zip_file)
    if not oversized:
        return

    st.warning(
        f"Skipped {len(oversized)} file(s) exceeding the size limit "
        f"({MAX_FILE_SIZE_MB} MB): " + ", ".join(oversized)
    )


def _render_duplicate_basename_warning(staged_files: list) -> None:
    """Warn when two or more staged files share a basename across folders.

    Since a zip's subfolder structure is now preserved (rather than
    flattened), two distinct files such as ``modulo_a/calc.f90`` and
    ``modulo_b/calc.f90`` can legitimately both be staged. Forti4D analyzes
    each as a distinct file internally, but the ``File`` column in its
    reports only shows the basename — so results for same-named files
    across folders may be hard to tell apart there. This warning surfaces
    that ambiguity without dropping any file.

    :param staged_files: The merged, deduplicated list of staged files.
    """
    basenames_seen: dict[str, list[str]] = {}
    for staged_file in staged_files:
        basename = Path(staged_file.name).name
        basenames_seen.setdefault(basename, []).append(staged_file.name)

    duplicated_basenames = [
        basename for basename, paths in basenames_seen.items() if len(paths) > 1
    ]
    if not duplicated_basenames:
        return

    st.warning(
        "Duplicate filenames detected across different folders: "
        + ", ".join(duplicated_basenames)
        + ". Forti4D analyzes each file separately, but the 'File' column "
        "in reports may not distinguish them from each other."
    )


def _is_zip_sourced(staged_file_name: str) -> bool:
    """Return whether a staged file's name indicates it came from the zip.

    Only `extract_zip_entries` preserves subfolder structure in the staged
    name (e.g. ``"modulo_a/calc.f90"``) — direct-mechanism files never
    contain a path separator, since the browser exposes only a plain
    basename for individually selected files (no ``webkitRelativePath``
    outside a ``webkitdirectory`` picker, which this app does not use).

    :param staged_file_name: A :class:`fortriage.uploads.StagedFile`'s
        ``.name``.
    """
    return "/" in staged_file_name


def _render_staged_file_chips(staged_files: list) -> None:
    """Render each staged file as a chip; zip-sourced chips are removable.

    Direct-mechanism chips have no "×": the user removes those from the
    direct uploader's own native control instead, which Streamlit already
    keeps correctly in sync (unlike removing a *single* file from either
    uploader's state via this app's own code, which has no supported API).
    Clicking a zip-sourced chip's "×" adds its name to
    ``state.excluded_filenames`` and reruns so it drops out of the next
    merge — this does not require resetting either uploader, since the
    zip uploader's own control only ever shows the single zip file, never
    its individual entries.
    """
    if not staged_files:
        return

    for staged_file in staged_files:
        chip_col, remove_col = st.columns([8, 1])
        chip_col.write(staged_file.name)
        if _is_zip_sourced(staged_file.name):
            if remove_col.button("×", key=f"remove_{staged_file.name}"):
                st.session_state.excluded_filenames.add(staged_file.name)
                st.rerun()
        else:
            remove_col.write("")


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
                dest.parent.mkdir(parents=True, exist_ok=True)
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

    # Each widget below is given an explicit `key=`. Without one, Streamlit
    # computes the widget's internal identity partly from its `value=`/
    # `index=` argument (see `compute_and_register_element_id`); since that
    # argument here is itself derived from `state.overview_filters` — which
    # this same function rewrites at the end of every render — the widget's
    # identity and the session-state write can race across reruns, requiring
    # the user to repeat the interaction. An explicit `key=` makes Streamlit
    # own the widget's value in `session_state[key]` directly, removing that
    # circular value->identity dependency (the fix documented by Streamlit
    # for this exact symptom: "Widget updating for every second input when
    # using session state").
    search = search_col.text_input(
        "Search", value=filters["search"], key="overview_search"
    )

    type_options = ["ALL", *sorted(prioritization["Type"].unique())]
    type_index = (
        type_options.index(filters["type"]) if filters["type"] in type_options else 0
    )
    type_filter = type_col.selectbox(
        "Type", options=type_options, index=type_index, key="overview_type_filter"
    )

    tier_options = ["ALL", *TIER_ORDER]
    tier_index = (
        tier_options.index(filters["tier"]) if filters["tier"] in tier_options else 0
    )
    tier_filter = tier_col.selectbox(
        "Tier", options=tier_options, index=tier_index, key="overview_tier_filter"
    )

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

    # `key=` includes `overview_table_reset_token` so `unit_modal.py`'s
    # "Close" button can force a fresh, selection-less table widget by
    # bumping the token — otherwise the table's row selection persists
    # across reruns and immediately reopens the just-closed modal.
    reset_token = st.session_state.overview_table_reset_token
    event = st.dataframe(
        filtered_df[TABLE_COLUMNS],
        use_container_width=True,
        on_select="rerun",
        selection_mode="single-row",
        key=f"overview_table_{reset_token}",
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
