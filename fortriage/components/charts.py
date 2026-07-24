"""Altair chart builders for the Overview results view.

Used by ``views/overview.py`` to render the tier distribution donut and the
complexity/coupling scatter plot from the current run's complete, unfiltered
``report_prioritization.csv``. Per the non-negotiable Streamlit/Altair
constraint, each builder returns a single fully independent ``alt.Chart`` —
never composed via ``hconcat``/``vconcat``/``layer``, and never sharing an
``on_select`` selection between the two charts. Each chart is rendered with
its own ``st.altair_chart`` call by the caller.
"""

from __future__ import annotations

import altair as alt
import pandas as pd

from fortriage.config import TIER_COLORS, TIER_ORDER

_TIER_COLOR_SCALE: alt.Scale = alt.Scale(
    domain=TIER_ORDER, range=[TIER_COLORS[tier] for tier in TIER_ORDER]
)
"""Shared tier color domain/range, ordered to match ``TIER_ORDER`` exactly,
so both charts use an identical tier color scheme."""


def tier_distribution_chart(prioritization: pd.DataFrame) -> alt.Chart:
    """Build the "Distribution by tier" donut chart.

    Counts rows per ``Priority`` value directly via Altair's ``count()``
    aggregate transform — no pandas pre-aggregation needed.

    :param prioritization: The complete, unfiltered ``report_prioritization.csv``
        DataFrame for the current run.
    :return: A single self-contained ``alt.Chart``, independent of any other
        chart.
    """
    return (
        alt.Chart(prioritization)
        .mark_arc(innerRadius=60)
        .encode(
            theta=alt.Theta("count()", type="quantitative"),
            color=alt.Color(
                "Priority:N",
                scale=_TIER_COLOR_SCALE,
                legend=alt.Legend(title="Tier"),
            ),
        )
        .properties(title="Distribution by tier")
    )


def cc_fanin_scatter_chart(prioritization: pd.DataFrame) -> alt.Chart:
    """Build the "Complexity vs. coupling" scatter chart.

    Plots ``CC`` against ``Fan_In``, colored by ``Priority`` (same tier color
    scheme as the donut) and sized by ``Pct_Legacy``.

    :param prioritization: The complete, unfiltered ``report_prioritization.csv``
        DataFrame for the current run.
    :return: A single self-contained ``alt.Chart``, independent of any other
        chart. Pan/zoom interactivity is enabled via ``.interactive()`` — not
        a shared selection.
    """
    return (
        alt.Chart(prioritization)
        .mark_circle()
        .encode(
            x=alt.X("CC:Q", title="Cyclomatic Complexity"),
            y=alt.Y("Fan_In:Q", title="Fan-In"),
            color=alt.Color(
                "Priority:N",
                scale=_TIER_COLOR_SCALE,
                legend=alt.Legend(title="Tier"),
            ),
            size=alt.Size("Pct_Legacy:Q", title="% Legacy"),
            tooltip=["File", "Unit", "CC", "Fan_In", "Pct_Legacy", "Priority"],
        )
        .properties(title="Complexity vs. coupling")
        .interactive()
    )
