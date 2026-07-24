"""Labeled proportional bar component for single-metric visualization.

Used by ``views/drilldown.py`` to render Complexity, Coupling, and Density
metrics as bars scaled against the maximum value observed for that column
across the entire consolidated report of the current run.
"""

from __future__ import annotations

import streamlit as st


def render_metric_bar(
    label: str, value: float, max_value: float, unit: str = ""
) -> None:
    """Render ``label`` with a horizontal proportional bar and the raw value.

    The bar's fill proportion is ``value / max_value``, clamped to the
    ``[0.0, 1.0]`` range expected by ``st.progress``. When ``max_value`` is
    ``0``, the bar renders fully empty (0%-filled) instead of dividing by
    zero.

    :param label: Metric name shown above the bar (e.g. ``"Cyclomatic
        Complexity"``).
    :param value: The current unit's value for this metric.
    :param max_value: The maximum value of this metric across the entire
        consolidated report for the current run. Must be ``>= 0``.
    :param unit: Optional suffix appended to the displayed raw value (e.g.
        ``"%"``).
    """
    if max_value == 0:
        fraction = 0.0
    else:
        fraction = value / max_value

    fraction = max(0.0, min(1.0, fraction))

    display_value = f"{value:g}{unit}"
    st.caption(f"{label}: {display_value}")
    st.progress(fraction)
