"""Executive Summary view: KPI cards and literal markdown from `PROJECT_SUMMARY.md`.

This module owns the Executive Summary tab of the dashboard. In the empty
state (``state.pipeline_result is None``) it renders a fallback message. In
the results state, it splits ``project_summary`` markdown text on
``## N. Title`` headings, keyed exactly by the section numbers physically
present in the source text — never renumbered or gap-filled.
"""

from __future__ import annotations

import re

import streamlit as st

_SECTION_RE = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)

_KPI_BULLET_RE = re.compile(r"^- \*\*(.+?)\*\*:\s*(.+)$", re.MULTILINE)

_KPI_LABELS: list[str] = [
    "Total Files",
    "Total Lines of Code (LOC)",
    "Total Program Units",
    "Average LOC per file",
]
"""The 4 documented Executive Summary KPI labels (design.md Data Models).

Always looked up in this order regardless of which bullets are actually
present in section 1's parsed dict — a missing bullet renders "—" for its
card rather than skipping the card entirely.
"""


def render() -> None:
    """Dispatch to the empty-state fallback or the section-split flow."""
    if st.session_state.pipeline_result is None:
        st.info("Run an analysis from the Overview tab to see the executive summary.")
        return

    project_summary = st.session_state.pipeline_result.project_summary
    sections = _split_markdown_sections(project_summary)

    section_1_text = sections.get(1, "")
    metrics = _parse_global_metrics(section_1_text)
    _render_kpi_cards(metrics)
    _render_remaining_sections(sections)


# ── Private helpers ──────────────────────────────────────────────────────────


def _split_markdown_sections(markdown_text: str) -> dict[int, str]:
    """Split *markdown_text* on `## N. Title` headings.

    :param markdown_text: The full `PROJECT_SUMMARY.md` content.
    :return: A dict keyed exactly by the section numbers physically present
        in *markdown_text* (via regex match, never renumbered or
        gap-filled). Each value is that section's full text — its own
        `## N. Title` heading line through the start of the next heading,
        or the end of the string for the last section.
    """
    matches = list(_SECTION_RE.finditer(markdown_text))
    sections: dict[int, str] = {}
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown_text)
        sections[int(m.group(1))] = markdown_text[start:end]
    return sections


def _parse_global_metrics(section_1_text: str) -> dict[str, str]:
    """Extract `- **Label**: Value` bullet pairs from section 1 only.

    :param section_1_text: The full text of section 1 (or an empty string
        when section 1 is absent from the document).
    :return: A dict mapping each bullet's exact `Label` text (as captured,
        no normalization) to its `Value` text (stripped of trailing
        whitespace). Parses whatever bullets are actually present,
        generically — does not assume any specific labels or count.
    """
    return {
        label: value.rstrip() for label, value in _KPI_BULLET_RE.findall(section_1_text)
    }


def _render_kpi_cards(metrics: dict[str, str]) -> None:
    """Render one KPI card per documented label, degrading missing ones to "—".

    :param metrics: The dict returned by :func:`_parse_global_metrics`.
        Every one of the 4 documented KPI labels (`_KPI_LABELS`) is
        rendered as its own card regardless of which keys are actually
        present here — a missing label renders "—" for that card while
        every other card still renders normally.
    """
    columns = st.columns(len(_KPI_LABELS))
    for column, label in zip(columns, _KPI_LABELS):
        column.metric(label, metrics.get(label, "—"))


def _render_remaining_sections(sections: dict[int, str]) -> None:
    """Render every section other than section 1 as literal markdown.

    :param sections: The dict returned by :func:`_split_markdown_sections`.
        Section 1 is skipped here since it is already rendered as KPI
        cards by :func:`_render_kpi_cards`. Every other key present is
        rendered in ascending numeric order via `st.markdown`, verbatim —
        no modification or re-formatting of the source text.
    """
    for key in sorted(k for k in sections if k != 1):
        st.markdown(sections[key])
