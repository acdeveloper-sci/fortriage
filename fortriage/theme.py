"""Global CSS overrides for ForTriage UI refinements.

This module centralizes all CSS injected via ``st.html`` to close visual
gaps between the Streamlit native theme (configured in
``.streamlit/config.toml``) and the ForTriage mockups. Rules are added
incrementally, vista by vista, as each view is refined.

Call :func:`inject_css` exactly once from ``app.main()`` — before any
view rendering — so the ``<style>`` block is emitted at the top of the
page on every script rerun.
"""

from __future__ import annotations

import streamlit as st


def inject_css() -> None:
    """Emit a single ``<style>`` block with all CSS overrides.

    Rules are added incrementally as each vista is refined.
    """
    css = """
    /* 3.3 — Sidebar nav buttons: left-align text */
    [data-testid="stSidebar"] button[kind="secondary"] p,
    [data-testid="stSidebar"] button[kind="primary"] p {
        text-align: left;
    }

    /* 3.3 — Sidebar active button: border-left accent only, no filled bg */
    [data-testid="stSidebar"] button[kind="primary"] {
        border-left: 3px solid #E8874A !important;
        border-right: 1px solid transparent !important;
        border-top: 1px solid transparent !important;
        border-bottom: 1px solid transparent !important;
        background-color: transparent !important;
        color: inherit;
    }

    /* 3.2 — Red progress bars in Drilldown metric bars */
    [data-testid="stProgress"] > div > div > div {
        background-color: #D64545 !important;
    }

    /* 3.5 — Monospace font in dataframe cells */
    [data-testid="stDataFrame"] td,
    [data-testid="stDataFrame"] th {
        font-family: monospace !important;
    }

    /* Report Explorer: solid fill on selected segmented control tab */
    button[data-variant="segmented_control"][data-selected="true"] {
        background-color: #E8874A !important;
        color: white !important;
    }
    button[data-variant="segmented_control"][data-selected="true"] p {
        color: white !important;
    }
    """

    if css.strip():
        st.html(f"<style>{css}</style>")
