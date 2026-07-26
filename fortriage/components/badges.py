"""Colored badge and chip-list components for tier and reachability display.

Used by ``views/overview.py`` (table and modal), ``views/drilldown.py``
(header tier/score and Reachability section), and ``components/unit_modal.py``
to render tier and reachability status as colored pills, and small chip lists
(e.g. ``Via_Entry_Points``) as space-separated tags. Streamlit has no native
badge widget, so these render a small styled ``<span>`` via ``st.markdown``
with ``unsafe_allow_html=True`` — the standard pattern for colored pills in
Streamlit apps.
"""

from __future__ import annotations

import html

import streamlit as st

from fortriage.config import REACHABILITY_COLORS, TIER_COLORS, TIER_ORDER

_FALLBACK_COLOR: str = "#9AA5B1"
"""Neutral gray used when a tier or status value is not a recognized key."""


def _render_pill(label: str, color: str) -> None:
    """Render a single colored pill with white text via inline HTML.

    :param label: Text shown inside the pill. Escaped before interpolation.
    :param color: Hex background color for the pill.
    """
    safe_label = html.escape(label)
    st.markdown(
        f'<span style="background-color:{color}; color:white; '
        f"padding:2px 10px; border-radius:12px; font-size:0.85em; "
        f'font-weight:600; display:inline-block;">{safe_label}</span>',
        unsafe_allow_html=True,
    )


def render_tier_badge(tier: str) -> None:
    """Render ``tier`` as a colored pill using ``TIER_COLORS``.

    Falls back to a neutral gray color instead of raising when ``tier`` is
    not a recognized key of ``TIER_COLORS``.

    :param tier: Tier name (e.g. ``"CRITICAL"``, ``"HIGH"``).
    """
    color = TIER_COLORS.get(tier, _FALLBACK_COLOR)
    _render_pill(tier, color)


def render_reachability_badge(status: str) -> None:
    """Render ``status`` as a colored pill using ``REACHABILITY_COLORS``.

    Falls back to a neutral gray color instead of raising when ``status`` is
    not a recognized key of ``REACHABILITY_COLORS``.

    :param status: Reachability status (e.g. ``"REACHABLE"``,
        ``"UNREACHABLE"``, ``"ENTRY_POINT"``).
    """
    color = REACHABILITY_COLORS.get(status, _FALLBACK_COLOR)
    _render_pill(status, color)


def render_chip_list(items: list[str]) -> None:
    """Render ``items`` as space-separated light chips, or "—" when empty.

    Each item's text is HTML-escaped before interpolation, since chip list
    values (e.g. ``Via_Entry_Points`` entries) are data-derived strings, not
    from a closed set of known values.

    :param items: Chip labels to render. ``None`` or an empty list renders
        the literal string "—" instead of an empty chip row.
    """
    if not items:
        st.markdown("—")
        return

    chips = "".join(
        f'<span style="background-color:#EEF1F4; color:#333; '
        f"padding:2px 8px; border-radius:10px; font-size:0.85em; "
        f'display:inline-block; margin:2px;">{html.escape(item)}</span>'
        for item in items
    )
    st.markdown(chips, unsafe_allow_html=True)


_TIER_DESCRIPTIONS: dict[str, str] = {
    "CRITICAL": "Highest priority: complex, heavily coupled, and reachable.",
    "HIGH": "High priority: significant complexity or coupling.",
    "MEDIUM": "Moderate priority: worth reviewing, not urgent.",
    "LOW": "Low priority: simple and/or loosely coupled.",
    "DEAD_CODE": "Unreachable from any entry point.",
}
"""Short human-readable description per tier, shown in the legend popover."""


def render_tier_legend() -> None:
    """Render an ``st.popover`` explaining every tier and the score range.

    Tier names/colors are read directly from ``TIER_ORDER``/``TIER_COLORS``
    so this never duplicates that text independently — it always reflects
    whatever tiers ``config.py`` currently defines.
    """
    with st.popover("What do tiers and score mean?"):
        st.caption(
            "Score (0-100) reflects overall migration priority: complexity, "
            "coupling, and reachability combined. Higher score = higher "
            "priority to triage."
        )
        for tier in TIER_ORDER:
            render_tier_badge(tier)
            st.caption(_TIER_DESCRIPTIONS.get(tier, ""))
