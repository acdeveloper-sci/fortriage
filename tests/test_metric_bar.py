"""Unit tests for :mod:`fortriage.components.metric_bar`.

Covers the proportional bar rendering contract of ``render_metric_bar``:

- Zero-``max_value`` edge case renders a 0%-filled bar without dividing by
  zero.
- Fill proportion equals ``value / max_value`` for representative non-zero
  cases.
- Values exceeding ``max_value`` are clamped to a fraction of ``1.0``.
- The raw label/value are passed to ``st.caption``.

Validates: Requirements 9.1, 9.2
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from fortriage.components.metric_bar import render_metric_bar


# ── Zero max_value edge case (Requirement 9.2) ──────────────────────────────


def test_zero_max_value_renders_zero_filled_bar_without_raising() -> None:
    """max_value == 0 renders a 0%-filled bar instead of dividing by zero."""
    with patch("fortriage.components.metric_bar.st") as mock_st:
        render_metric_bar("Fan-In", 5.0, 0.0)

    mock_st.progress.assert_called_once_with(0.0)


# ── Fill proportion equals value / max_value (Requirement 9.1) ─────────────


@pytest.mark.parametrize(
    ("value", "max_value", "expected_fraction"),
    [
        (5, 10, 0.5),
        (10, 10, 1.0),
        (0, 10, 0.0),
        (3, 4, 0.75),
    ],
)
def test_fraction_equals_value_over_max_value(
    value: float, max_value: float, expected_fraction: float
) -> None:
    """Fill proportion equals value / max_value for representative cases."""
    with patch("fortriage.components.metric_bar.st") as mock_st:
        render_metric_bar("Metric", value, max_value)

    mock_st.progress.assert_called_once_with(expected_fraction)


# ── Clamping behavior ────────────────────────────────────────────────────────


def test_value_exceeding_max_value_is_clamped_to_one() -> None:
    """value > max_value clamps the fraction to 1.0, not a value above it."""
    with patch("fortriage.components.metric_bar.st") as mock_st:
        render_metric_bar("CC", 15.0, 10.0)

    mock_st.progress.assert_called_once_with(1.0)


# ── st.caption receives label and raw value ─────────────────────────────────


def test_caption_includes_label_and_raw_value() -> None:
    """st.caption is called with a string containing the label and value."""
    with patch("fortriage.components.metric_bar.st") as mock_st:
        render_metric_bar("Cyclomatic Complexity", 7.0, 10.0)

    caption_text = mock_st.caption.call_args[0][0]
    assert "Cyclomatic Complexity" in caption_text
    assert "7" in caption_text
