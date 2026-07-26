"""Property test: charts always reflect the full corpus, regardless of filters.

Property 8: Charts always reflect the full corpus, independent of table
    filters
    Validates: Requirements 5.4

Changing any of the 3 table filters (search, type, tier) never changes the
data backing either Altair chart. Both ``tier_distribution_chart`` and
``cc_fanin_scatter_chart`` are always called with the complete, unfiltered
``result.prioritization`` DataFrame for the current run, regardless of what
``st.session_state.overview_filters`` holds.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st_hyp

from fortriage.views.overview import _render_results

# ── Fixture corpus ───────────────────────────────────────────────────────────
#
# A fixed, representative corpus reused across all hypothesis examples. Only
# the filter state varies per example; the corpus content itself isn't what
# is being tested here.

_PRIORITIZATION_FIXTURE = pd.DataFrame(
    {
        "File": ["a.f90", "a.f90", "b.f90", "c.f90"],
        "Unit": ["sub_a", "func_b", "sub_c", "prog_d"],
        "Type": ["SUBROUTINE", "FUNCTION", "SUBROUTINE", "PROGRAM"],
        "CC": [3, 12, 7, 1],
        "Fan_In": [2, 5, 0, 1],
        "Pct_Legacy": [10.0, 80.0, 45.0, 0.0],
        "Score": [15.0, 90.0, 40.0, 2.0],
        "Priority": ["LOW", "CRITICAL", "HIGH", "DEAD_CODE"],
        "Reachability_Status": [
            "REACHABLE",
            "REACHABLE",
            "UNREACHABLE",
            "UNREACHABLE",
        ],
        "Clone_Status": ["UNIQUE", "UNIQUE", "SIMILAR", "UNIQUE"],
        "Strategy": ["REWRITE", "REWRITE", "WRAP", "RETIRE"],
    }
)


@given(
    search=st_hyp.text(max_size=20),
    type_filter=st_hyp.sampled_from(
        ["ALL", "SUBROUTINE", "FUNCTION", "PROGRAM", "MODULE"]
    ),
    tier_filter=st_hyp.sampled_from(
        ["ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW", "DEAD_CODE"]
    ),
)
@settings(max_examples=100)
def test_charts_always_receive_full_unfiltered_dataframe(
    search: str, type_filter: str, tier_filter: str
) -> None:
    """Both chart builders are always called with the full, unfiltered corpus.

    Validates: Requirements 5.4
    """
    fake_result = MagicMock(name="PipelineResult")
    fake_result.prioritization = _PRIORITIZATION_FIXTURE

    fake_state = SimpleNamespace(
        run_id="run_test",
        overview_filters={
            "search": search,
            "type": type_filter,
            "tier": tier_filter,
        },
        overview_table_reset_token=0,
    )

    with (
        patch("fortriage.views.overview.st") as mock_st,
        # `render_tier_legend` calls the real `st.popover` (imported directly
        # into `overview.py`'s namespace, not patched by `mock_st` above,
        # which only stands in for `fortriage.views.overview.st`). It is
        # unrelated to the data-independence property under test here, so
        # it is mocked out to keep this test focused and fast.
        patch("fortriage.views.overview.render_tier_legend"),
        patch(
            "fortriage.views.overview.tier_distribution_chart",
            return_value=MagicMock(),
        ) as mock_tier_chart,
        patch(
            "fortriage.views.overview.cc_fanin_scatter_chart",
            return_value=MagicMock(),
        ) as mock_scatter_chart,
    ):

        def _make_columns(spec):
            count = spec if isinstance(spec, int) else len(spec)
            cols = [MagicMock() for _ in range(count)]
            if count == 3:
                # The 3-column filter widget row: wire each mocked column's
                # widget call to return the corresponding hypothesis-generated
                # filter value, so `_filter_table` receives real strings
                # instead of unconfigured MagicMocks.
                cols[0].text_input.return_value = search
                cols[1].selectbox.return_value = type_filter
                cols[2].selectbox.return_value = tier_filter
            return cols

        mock_st.session_state = fake_state
        mock_st.columns.side_effect = _make_columns
        # No row selected: `.selection["rows"]` must be an empty list so the
        # row-click handling added for the unit-detail modal is a no-op here.
        mock_st.dataframe.return_value = SimpleNamespace(selection={"rows": []})

        _render_results(fake_result)

    tier_chart_arg = mock_tier_chart.call_args[0][0]
    scatter_chart_arg = mock_scatter_chart.call_args[0][0]

    assert tier_chart_arg.equals(fake_result.prioritization)
    assert scatter_chart_arg.equals(fake_result.prioritization)
    assert len(tier_chart_arg) == len(fake_result.prioritization)
    assert len(scatter_chart_arg) == len(fake_result.prioritization)
