"""Property test: Executive Summary section splitting never renumbers or
fills gaps.

Property 7: Executive Summary never renumbers or fills gaps
    Validates: Requirements 10.1, 10.4

For any markdown text containing an arbitrary subset of `## N. Title`
headings, `_split_markdown_sections` must return a dict keyed EXACTLY by
the section numbers physically present in the text — never renumbered
(e.g. `{2, 5, 9}` must stay `{2, 5, 9}`, not become `{1, 2, 3}`) and never
gap-filled (missing numbers must simply be absent, not synthesized).

`_split_markdown_sections` is a pure function (str -> dict[int, str]), so
this property is tested by calling it directly, with no Streamlit mocking
required.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st_hyp

from fortriage.views.executive_summary import (
    _KPI_LABELS,
    _parse_global_metrics,
    _render_kpi_cards,
    _split_markdown_sections,
)


def _build_markdown(numbers: list[int]) -> str:
    """Build synthetic markdown with one `## N. Title` heading per number.

    :param numbers: The section numbers to render as headings, in the
        order given.
    :return: A markdown string with one heading + short body paragraph
        per number in *numbers*.
    """
    parts = []
    for n in numbers:
        parts.append(f"## {n}. Section Title {n}\n\nSome body text for section {n}.\n")
    return "\n".join(parts)


@given(numbers=st_hyp.sets(st_hyp.integers(min_value=1, max_value=10), max_size=8))
@settings(max_examples=100)
def test_split_keys_exactly_match_generated_subset(numbers: set[int]) -> None:
    """The returned key set is exactly the generated subset of numbers.

    Never renumbered (no remapping to a contiguous sequence) and never
    gap-filled (missing numbers stay absent).

    Validates: Requirements 10.1, 10.4
    """
    markdown_text = _build_markdown(sorted(numbers))

    result = _split_markdown_sections(markdown_text)

    assert set(result.keys()) == numbers


@given(numbers=st_hyp.sets(st_hyp.integers(min_value=1, max_value=10), max_size=8))
@settings(max_examples=100)
def test_split_captures_correct_body_per_section(numbers: set[int]) -> None:
    """Each section's value contains its own heading text, proving the
    correct body was captured for the correct key (not just a correct key
    set).

    Validates: Requirements 10.1, 10.4
    """
    markdown_text = _build_markdown(sorted(numbers))

    result = _split_markdown_sections(markdown_text)

    for n in numbers:
        assert f"## {n}. Section Title {n}" in result[n]


def test_split_empty_string_returns_empty_dict() -> None:
    """An empty string has no headings, so the result is an empty dict.

    Validates: Requirements 10.1, 10.4
    """
    assert _split_markdown_sections("") == {}


def test_split_text_without_headings_returns_empty_dict() -> None:
    """Text with no `## N. Title` headings at all returns an empty dict.

    Validates: Requirements 10.1, 10.4
    """
    assert _split_markdown_sections("some text with no headings") == {}


# ── Missing-KPI-bullet edge case ──────────────────────────────────────────────
#
# Validates: Requirements 10.5
#
# `_parse_global_metrics` is generic: it simply doesn't find a bullet that
# isn't in the text. `_render_kpi_cards` is the piece that must degrade a
# missing label to "—" rather than skipping that card. These two tests
# cover both halves of that contract for a fixture missing exactly one of
# the four documented KPI bullets.

_SECTION_1_MISSING_AVG_LOC = (
    "## 1. Global Metrics\n\n"
    "- **Total Files**: 42\n"
    "- **Total Lines of Code (LOC)**: 12345\n"
    "- **Total Program Units**: 340\n"
)


def test_parse_global_metrics_omits_missing_bullet_key_entirely() -> None:
    """A section-1 fixture missing "Average LOC per file" has no such key.

    The other 3 documented labels are present with their correct values.

    Validates: Requirements 10.5
    """
    result = _parse_global_metrics(_SECTION_1_MISSING_AVG_LOC)

    assert result == {
        "Total Files": "42",
        "Total Lines of Code (LOC)": "12345",
        "Total Program Units": "340",
    }
    assert "Average LOC per file" not in result


def test_render_kpi_cards_renders_placeholder_for_missing_card_only() -> None:
    """The missing card renders "—"; the other 3 render their real values.

    Exactly `len(_KPI_LABELS)` `st.metric(...)` calls happen in total,
    proving the missing bullet degrades its own card instead of shrinking
    the number of rendered cards.

    Validates: Requirements 10.5
    """
    metrics = _parse_global_metrics(_SECTION_1_MISSING_AVG_LOC)

    created_columns: list[MagicMock] = []

    def _make_columns(spec):
        count = spec if isinstance(spec, int) else len(spec)
        cols = [MagicMock() for _ in range(count)]
        created_columns.extend(cols)
        return cols

    with patch("fortriage.views.executive_summary.st") as mock_st:
        mock_st.columns.side_effect = _make_columns

        _render_kpi_cards(metrics)

    columns = created_columns
    assert len(columns) == len(_KPI_LABELS)

    assert mock_st.metric.call_count == len(_KPI_LABELS)

    for call_args, label in zip(mock_st.metric.call_args_list, _KPI_LABELS):
        called_label, called_value = call_args[0]
        expected_value = metrics.get(label, "—")
        assert called_label == label
        assert called_value == expected_value
        if label == "Average LOC per file":
            assert expected_value == "—"
        else:
            assert expected_value != "—"
