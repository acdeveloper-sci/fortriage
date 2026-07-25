"""Unit tests for Report Explorer's rendered column sets.

Property 4: Rendered columns match the verified real structure exactly
    (Report Explorer slice)
    Validates: Requirements 13.1, 11.4

Each `_render_*_table` helper restricts the DataFrame passed to
`st.dataframe` to its verified column list (14 / 6 / 8 columns for
Migration Strategy / Common Coupling / Clones respectively), and Migration
Strategy rows are rendered in file order, never grouped or sorted by
`Strategy`.
"""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd

from fortriage.views.report_explorer import (
    _CLONES_COLUMNS,
    _COMMON_COUPLING_COLUMNS,
    _MIGRATION_STRATEGY_COLUMNS,
    _render_clones_table,
    _render_common_coupling_table,
    _render_migration_strategy_table,
)

# ── Column count/exactness tests ─────────────────────────────────────────────
#
# Each fixture includes every verified column PLUS one extra debug column,
# to prove the render function actually restricts columns rather than
# passing the DataFrame through unchanged.


def test_migration_strategy_table_renders_exactly_verified_columns() -> None:
    """`_render_migration_strategy_table` restricts to the 14 verified columns.

    Validates: Requirements 13.1, 11.4
    """
    fixture = pd.DataFrame(
        {col: [f"{col}_1", f"{col}_2"] for col in _MIGRATION_STRATEGY_COLUMNS}
    )
    fixture["Internal_Debug_Col"] = ["debug_1", "debug_2"]

    with patch("fortriage.views.report_explorer.st") as mock_st:
        _render_migration_strategy_table(fixture)

    passed_df = mock_st.dataframe.call_args[0][0]

    assert list(passed_df.columns) == _MIGRATION_STRATEGY_COLUMNS
    assert len(passed_df.columns) == 14
    assert "Internal_Debug_Col" not in passed_df.columns


def test_common_coupling_table_renders_exactly_verified_columns() -> None:
    """`_render_common_coupling_table` restricts to the 6 verified columns.

    Validates: Requirements 13.1, 11.4
    """
    fixture = pd.DataFrame(
        {col: [f"{col}_1", f"{col}_2"] for col in _COMMON_COUPLING_COLUMNS}
    )
    fixture["Internal_Debug_Col"] = ["debug_1", "debug_2"]

    with patch("fortriage.views.report_explorer.st") as mock_st:
        _render_common_coupling_table(fixture)

    passed_df = mock_st.dataframe.call_args[0][0]

    assert list(passed_df.columns) == _COMMON_COUPLING_COLUMNS
    assert len(passed_df.columns) == 6
    assert "Internal_Debug_Col" not in passed_df.columns


def test_clones_table_renders_exactly_verified_columns() -> None:
    """`_render_clones_table` restricts to the 8 verified columns.

    Validates: Requirements 13.1, 11.4
    """
    fixture = pd.DataFrame({col: [f"{col}_1", f"{col}_2"] for col in _CLONES_COLUMNS})
    fixture["Internal_Debug_Col"] = ["debug_1", "debug_2"]

    with patch("fortriage.views.report_explorer.st") as mock_st:
        _render_clones_table(fixture)

    passed_df = mock_st.dataframe.call_args[0][0]

    assert list(passed_df.columns) == _CLONES_COLUMNS
    assert len(passed_df.columns) == 8
    assert "Internal_Debug_Col" not in passed_df.columns


# ── File-order preservation test (Requirement 11.3) ─────────────────────────


def test_migration_strategy_table_preserves_file_order() -> None:
    """Rows are rendered in the input's exact order, never grouped by `Strategy`.

    The fixture's `Strategy` values are deliberately interleaved
    (`REWRITE`, `KEEP`, `REWRITE`, `RETIRE`) so any sorting or grouping by
    `Strategy` would change the row order and fail this assertion.

    Validates: Requirements 11.3
    """
    row_order = ["unit_a", "unit_b", "unit_c", "unit_d"]
    fixture = pd.DataFrame(
        {
            "Priority_Num": [1, 2, 3, 4],
            "Strategy": ["REWRITE", "KEEP", "REWRITE", "RETIRE"],
            "File": ["a.f90", "b.f90", "c.f90", "d.f90"],
            "Unit": row_order,
            "Type": ["SUBROUTINE", "FUNCTION", "SUBROUTINE", "PROGRAM"],
            "ICM": [1.0, 2.0, 3.0, 4.0],
            "IVC": [1.0, 2.0, 3.0, 4.0],
            "Pct_Calc": [10.0, 20.0, 30.0, 40.0],
            "Pct_Control": [10.0, 20.0, 30.0, 40.0],
            "Pct_Legacy": [10.0, 20.0, 30.0, 40.0],
            "Fan_In": [1, 2, 3, 4],
            "Fan_Out": [1, 2, 3, 4],
            "Reachability_Status": [
                "REACHABLE",
                "REACHABLE",
                "UNREACHABLE",
                "UNREACHABLE",
            ],
            "Explanation": ["e1", "e2", "e3", "e4"],
        }
    )

    with patch("fortriage.views.report_explorer.st") as mock_st:
        _render_migration_strategy_table(fixture)

    passed_df = mock_st.dataframe.call_args[0][0]

    assert list(passed_df["Unit"]) == row_order
