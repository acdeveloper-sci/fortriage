"""Drill-down view: searchable single-unit detail from the consolidated report.

This module owns the Drill-down tab of the dashboard. In the empty state
(``state.pipeline_result is None``) it renders a fallback message. In the
results state, it builds a searchable unit selector from
``report_consolidated.csv`` rows — pre-selecting ``state.selected_unit``
when set (modal handoff), otherwise defaulting to the alphabetically first
unit — as groundwork for the header and body sections added by later tasks.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from fortriage.components.badges import (
    render_chip_list,
    render_reachability_badge,
    render_tier_badge,
    render_tier_legend,
)
from fortriage.components.metric_bar import render_metric_bar


def render() -> None:
    """Dispatch to the empty-state fallback or the unit selector flow."""
    if st.session_state.pipeline_result is None:
        st.info("Run an analysis from the Overview tab to see unit drill-down details.")
        return

    st.title("Drill-down")
    st.caption("Consolidated report detail for a single unit.")
    render_tier_legend()

    consolidated = st.session_state.pipeline_result.consolidated
    options = _build_unit_options(consolidated)

    labels = list(options.keys())
    default_index = _resolve_default_index(
        labels, options, st.session_state.selected_unit
    )

    selected_label = st.selectbox("Select a unit", options=labels, index=default_index)
    file, unit = options[selected_label]

    row = consolidated[
        (consolidated["File"] == file) & (consolidated["Unit"] == unit)
    ].iloc[0]
    prioritization = st.session_state.pipeline_result.prioritization

    _render_header(file, unit, row["Type"], prioritization)
    _render_body_sections(row, consolidated)


# ── Private helpers ──────────────────────────────────────────────────────────


def _build_unit_options(consolidated: pd.DataFrame) -> dict[str, tuple[str, str]]:
    """Build the selectbox options dict, sorted alphabetically by `Unit`.

    :param consolidated: The full `report_consolidated.csv` DataFrame for
        the current run, one row per unit.
    :return: A dict mapping a display label (``"unit (file)"``) to the
        ``(file, unit)`` tuple, in ascending `Unit` order. Insertion order
        is preserved so the first entry is always the alphabetically first
        unit.
    """
    sorted_rows = consolidated.sort_values("Unit")
    return {
        f"{row.Unit} ({row.File})": (row.File, row.Unit)
        for row in sorted_rows.itertuples()
    }


def _resolve_default_index(
    labels: list[str],
    options: dict[str, tuple[str, str]],
    selected_unit: tuple[str, str] | None,
) -> int:
    """Determine the selectbox's default index for the current selection.

    :param labels: The ordered list of display labels (alphabetically
        first unit at index 0).
    :param options: The label -> ``(file, unit)`` mapping built by
        :func:`_build_unit_options`.
    :param selected_unit: ``state.selected_unit`` — either ``None`` or a
        ``(file, unit)`` tuple from a prior modal handoff.
    :return: The index of the label matching *selected_unit*, or ``0``
        (the alphabetically first unit) when *selected_unit* is ``None``
        or does not match any current option.
    """
    if selected_unit is None:
        return 0

    for index, label in enumerate(labels):
        if options[label] == selected_unit:
            return index

    return 0


def _lookup_tier_and_score(
    prioritization: pd.DataFrame, file: str, unit: str
) -> tuple[str, float] | None:
    """Cross-reference tier and score by the `(File, Unit)` composite key.

    :param prioritization: The full `report_prioritization.csv` DataFrame
        for the current run.
    :param file: The `File` value of the target unit (part of the
        `(File, Unit)` cross-reference key).
    :param unit: The `Unit` value of the target unit. Unit names are NOT
        unique across files in the corpus, so this must never be matched
        alone.
    :return: Returns `None` only if the `(file, unit)` pair has no
        matching row in `report_prioritization.csv` (the header must
        degrade gracefully rather than crash). If a match exists, the
        returned tier/score are from the same row identified by the full
        `(File, Unit)` pair — never a partial match on `Unit` alone.
    """
    match = prioritization[
        (prioritization["File"] == file) & (prioritization["Unit"] == unit)
    ]
    if match.empty:
        return None
    row = match.iloc[0]
    return (row["Priority"], float(row["Score"]))


def _render_header(
    file: str, unit: str, unit_type: str, prioritization: pd.DataFrame
) -> None:
    """Render the Drilldown header: unit/file/type, tier badge, and score.

    Tier and score come exclusively from the `(file, unit)` cross-reference
    against `prioritization` — never invented locally. Degrades to "—" for
    both values when no matching row exists, instead of raising.

    :param file: The `File` value of the selected unit.
    :param unit: The `Unit` value of the selected unit.
    :param unit_type: The `Type` value of the selected unit, sourced from
        the consolidated report row.
    :param prioritization: The full `report_prioritization.csv` DataFrame
        for the current run, used for the tier/score lookup.
    """
    header_col, badge_col = st.columns([4, 1])
    with header_col:
        st.subheader(f"`{unit}`")
        st.caption(f"`{file}` · {unit_type}")

    tier_and_score = _lookup_tier_and_score(prioritization, file, unit)

    if tier_and_score is None:
        with badge_col:
            st.write("Tier: —")
            st.metric("Score", "—")
        return

    tier, score = tier_and_score
    with badge_col:
        render_tier_badge(tier)
        st.metric("Score", score)


def _render_body_sections(
    consolidated_row: pd.Series, consolidated: pd.DataFrame
) -> None:
    """Orchestrate the Complexity, Coupling, Density, and Reachability sections.

    Laid out in a 2x2 grid matching the mockup: Complexity | Coupling on
    the first row, Density | Reachability on the second row.

    :param consolidated_row: The selected unit's row from `consolidated`.
    :param consolidated: The full `report_consolidated.csv` DataFrame for
        the current run, used to compute per-column maxes for metric bars.
    """
    left_top, right_top = st.columns(2)
    with left_top:
        with st.container(border=True):
            _render_complexity_section(consolidated_row, consolidated)
    with right_top:
        with st.container(border=True):
            _render_coupling_section(consolidated_row, consolidated)

    left_bottom, right_bottom = st.columns(2)
    with left_bottom:
        with st.container(border=True):
            _render_density_section(consolidated_row, consolidated)
    with right_bottom:
        with st.container(border=True):
            _render_reachability_section(consolidated_row, consolidated)


def _render_complexity_section(row: pd.Series, consolidated: pd.DataFrame) -> None:
    """Render the Complexity section: `CC`, `LOC`, `SLOC_net` metric bars.

    :param row: The selected unit's row from `consolidated`.
    :param consolidated: The full `report_consolidated.csv` DataFrame for
        the current run, used to compute per-column maxes.
    """
    st.subheader("Complexity")
    render_metric_bar("Cyclomatic Complexity", row["CC"], consolidated["CC"].max())
    render_metric_bar("Lines of code", row["LOC"], consolidated["LOC"].max())
    render_metric_bar(
        "Net lines of code", row["SLOC_net"], consolidated["SLOC_net"].max()
    )


def _render_coupling_section(row: pd.Series, consolidated: pd.DataFrame) -> None:
    """Render the Coupling section: `Fan_In`, `Fan_Out`, `N_Common_Blocks` bars.

    :param row: The selected unit's row from `consolidated`.
    :param consolidated: The full `report_consolidated.csv` DataFrame for
        the current run, used to compute per-column maxes.
    """
    st.subheader("Coupling")
    render_metric_bar("Fan-In", row["Fan_In"], consolidated["Fan_In"].max())
    render_metric_bar("Fan-Out", row["Fan_Out"], consolidated["Fan_Out"].max())
    render_metric_bar(
        "Common coupling vars",
        row["N_Common_Blocks"],
        consolidated["N_Common_Blocks"].max(),
    )


def _render_density_section(row: pd.Series, consolidated: pd.DataFrame) -> None:
    """Render the Density section: `Pct_Comment` and `CC_SLOC` metric bars.

    :param row: The selected unit's row from `consolidated`.
    :param consolidated: The full `report_consolidated.csv` DataFrame for
        the current run, used to compute per-column maxes.
    """
    st.subheader("Density")
    render_metric_bar(
        "Comment ratio",
        row["Pct_Comment"],
        consolidated["Pct_Comment"].max(),
        unit="%",
    )
    render_metric_bar(
        "Complexity density (CC/SLOC)", row["CC_SLOC"], consolidated["CC_SLOC"].max()
    )


def _render_reachability_section(row: pd.Series, consolidated: pd.DataFrame) -> None:
    """Render the Reachability section: `Status` badge, entry points, `Pct_Legacy`.

    :param row: The selected unit's row from `consolidated`.
    :param consolidated: The full `report_consolidated.csv` DataFrame for
        the current run, used to compute the `Pct_Legacy` max.
    """
    st.subheader("Reachability")
    render_reachability_badge(row["Status"])

    if pd.notna(row["Via_Entry_Points"]):
        via_entry_points = [
            v.strip() for v in str(row["Via_Entry_Points"]).split(";") if v.strip()
        ]
    else:
        via_entry_points = []
    render_chip_list(via_entry_points)

    render_metric_bar(
        "Pct_Legacy", row["Pct_Legacy"], consolidated["Pct_Legacy"].max(), unit="%"
    )
