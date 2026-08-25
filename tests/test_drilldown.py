"""Unit tests for the Drilldown view's pure cross-reference helper.

``_lookup_tier_and_score`` is a pure function (DataFrame + 2 strings ->
tuple | None), so it is tested by calling it directly, with no Streamlit
mocking required.

Validates: Requirements 8.3, 13.2
"""

from __future__ import annotations

import inspect
import re
from unittest.mock import MagicMock, patch

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st_hyp

from fortriage.views import drilldown
from fortriage.views.drilldown import _lookup_tier_and_score, _render_body_sections

# ── Fixture corpus ───────────────────────────────────────────────────────────
#
# The same `Unit` name ("calc_growth") deliberately appears in two different
# `File` values with different Priority/Score, to prove the lookup keys on
# the full (File, Unit) composite and never matches on `Unit` alone.

_PRIORITIZATION_FIXTURE = pd.DataFrame(
    {
        "File": ["utils.f90", "utils_copy.f90", "other.f90"],
        "Unit": ["calc_growth", "calc_growth", "helper"],
        "Priority": ["CRITICAL", "LOW", "MEDIUM"],
        "Score": [95.0, 10.0, 50.0],
    }
)


def test_lookup_returns_row_matching_first_file() -> None:
    """The row for `utils.f90` is returned, not the `utils_copy.f90` row.

    Validates: Requirements 8.3, 13.2
    """
    result = _lookup_tier_and_score(_PRIORITIZATION_FIXTURE, "utils.f90", "calc_growth")

    assert result == ("CRITICAL", 95.0)


def test_lookup_returns_row_matching_second_file() -> None:
    """The row for `utils_copy.f90` is returned, not the `utils.f90` row.

    Validates: Requirements 8.3, 13.2
    """
    result = _lookup_tier_and_score(
        _PRIORITIZATION_FIXTURE, "utils_copy.f90", "calc_growth"
    )

    assert result == ("LOW", 10.0)


def test_lookup_returns_none_when_file_does_not_match() -> None:
    """A `Unit`-alone match must never be substituted when `File` is masked.

    Even though "calc_growth" exists in the fixture, no row has
    `File == "nonexistent.f90"`, so the lookup must return `None` rather
    than falling back to a partial match on `Unit` alone.

    Validates: Requirements 13.2
    """
    result = _lookup_tier_and_score(
        _PRIORITIZATION_FIXTURE, "nonexistent.f90", "calc_growth"
    )

    assert result is None


# ── Property 2: Tier/score cross-reference is keyed by (File, Unit) ─────────
#
# Validates: Requirements 8.3, 13.2
#
# The fixed-example tests above prove the (File, Unit) keying for one
# hand-picked collision. This property generalizes that proof: for an
# arbitrary corpus where every file in a generated pool shares the exact
# same pool of `Unit` names (guaranteeing collisions across files on
# purpose), `_lookup_tier_and_score` must always return the row for the
# REQUESTED `(File, Unit)` pair, never another file's row for the same
# `Unit` name.
#
# Each `(file, unit)` pair gets a deterministic, injective score
# (`file_index * 1000 + unit_index`), so the returned score alone is
# enough to prove which row was actually matched.

_UNIT_POOL = ["calc_growth", "calc_metrics", "helper"]
_FILE_NAME_POOL = ["a.f90", "b.f90", "c.f90", "d.f90"]


def _build_colliding_corpus(files: list[str]) -> pd.DataFrame:
    """Build a corpus where every `file` has one row per `_UNIT_POOL` entry.

    Every `Unit` name in `_UNIT_POOL` deliberately appears once per `file`
    in *files*, so `Unit` alone never uniquely identifies a row. The score
    per `(file, unit)` pair is `file_index * 1000 + unit_index`, which is
    injective across the whole corpus.
    """
    rows = []
    for file_index, file in enumerate(files):
        for unit_index, unit in enumerate(_UNIT_POOL):
            rows.append(
                {
                    "File": file,
                    "Unit": unit,
                    "Priority": "MEDIUM",
                    "Score": float(file_index * 1000 + unit_index),
                }
            )
    return pd.DataFrame(rows)


@given(
    files=st_hyp.lists(
        st_hyp.sampled_from(_FILE_NAME_POOL), min_size=2, max_size=4, unique=True
    ),
    data=st_hyp.data(),
)
@settings(max_examples=100)
def test_property2_lookup_never_returns_another_files_row_for_same_unit(
    files: list[str], data: st_hyp.DataObject
) -> None:
    """The returned row always matches the requested `(File, Unit)` pair.

    Property 2: Tier/score cross-reference is keyed by (File, Unit), never
    Unit alone.

    Validates: Requirements 8.3, 13.2
    """
    target_file = data.draw(st_hyp.sampled_from(files))
    target_unit = data.draw(st_hyp.sampled_from(_UNIT_POOL))

    corpus = _build_colliding_corpus(files)

    result = _lookup_tier_and_score(corpus, target_file, target_unit)

    assert result is not None
    expected_score = float(
        files.index(target_file) * 1000 + _UNIT_POOL.index(target_unit)
    )
    _, score = result
    assert score == expected_score

    # Stronger, direct check: no OTHER file's score for the same unit name
    # is ever mistakenly returned, even though every other file also has a
    # row for `target_unit`.
    for other_file in files:
        if other_file == target_file:
            continue
        other_score = float(
            files.index(other_file) * 1000 + _UNIT_POOL.index(target_unit)
        )
        assert score != other_score


# ── Property 4 (Drilldown slice): Rendered columns match the verified real
# structure exactly ──────────────────────────────────────────────────────────
#
# Validates: Requirements 13.1, 8.7
#
# `report_consolidated.csv` has 34 real columns (per design.md's Data
# Models section, sourced from
# `.docs/forti4d-reference/forti4d/doc/scripts/consolidate.md`).
# `Clone_Status` and `Strategy` do NOT exist in that file at all — they only
# exist in `report_prioritization.csv` / `report_migration_strategy.csv`.
# Drilldown must never reference either name when reading a consolidated row.
#
# Three independent tests approach this from different angles:
#   1. Static source-text guard against literal "Clone_Status"/"Strategy".
#   2. Behavioral proof: render against a fixture row missing those columns
#      entirely, which would raise KeyError if they were ever accessed.
#   3. Column-membership: every `row["..."]` access in the module is a
#      subset of the verified `report_consolidated.csv` column list.

# The columns Drilldown actually reads from `report_consolidated.csv`, per
# design.md's Data Models table for this file (a subset of the real 34).
_VERIFIED_CONSOLIDATED_COLUMNS = {
    "File",
    "Unit",
    "Type",
    "CC",
    "LOC",
    "SLOC_net",
    "Fan_In",
    "Fan_Out",
    "N_Common_Blocks",
    "Pct_Comment",
    "CC_SLOC",
    "Status",
    "Via_Entry_Points",
    "Pct_Legacy",
}

_FORBIDDEN_COLUMNS = {"Clone_Status", "Strategy"}


def test_drilldown_source_never_contains_forbidden_column_literals() -> None:
    """The literal strings "Clone_Status" and "Strategy" never appear.

    A plain text scan of the module source is a simple, low-maintenance
    regression guard: if a future edit ever reintroduces either column
    name (e.g. copy-pasted from the Overview modal's grid), this test
    fails immediately regardless of which function the reference lives in.

    Validates: Requirements 13.1, 8.7
    """
    source = inspect.getsource(drilldown)

    assert "Clone_Status" not in source
    assert "Strategy" not in source


def _make_consolidated_fixture() -> tuple[pd.Series, pd.DataFrame]:
    """Build a fixture row/DataFrame with `Clone_Status`/`Strategy` omitted.

    Includes every column Drilldown's section renderers read from
    `report_consolidated.csv`, and deliberately nothing else — so any
    access of a column outside that set (in particular `Clone_Status` or
    `Strategy`) raises `KeyError` instead of silently succeeding.
    """
    data = {
        "File": "utils.f90",
        "Unit": "calc_growth",
        "Type": "SUBROUTINE",
        "CC": 5,
        "LOC": 40,
        "SLOC_net": 30,
        "Fan_In": 2,
        "Fan_Out": 3,
        "N_Common_Blocks": 1,
        "Pct_Comment": 12.5,
        "CC_SLOC": 0.16,
        "Status": "REACHABLE",
        "Via_Entry_Points": "main;init",
        "Pct_Legacy": 40.0,
    }
    row = pd.Series(data)
    consolidated = pd.DataFrame([data])
    return row, consolidated


def test_render_body_sections_never_accesses_forbidden_columns() -> None:
    """`_render_body_sections` runs without raising against a fixture that
    omits `Clone_Status`/`Strategy` entirely.

    If any section renderer ever accessed `row["Clone_Status"]` or
    `row["Strategy"]`, this would raise `KeyError` since the fixture
    intentionally does not define those keys.

    Validates: Requirements 13.1, 8.7
    """
    row, consolidated = _make_consolidated_fixture()

    with (
        patch("fortriage.views.drilldown.st") as mock_st,
        patch("fortriage.views.drilldown.render_metric_bar"),
        patch("fortriage.views.drilldown.render_reachability_badge"),
        patch("fortriage.views.drilldown.render_chip_list"),
    ):
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        _render_body_sections(row, consolidated)


_SECTION_FUNCTION_NAMES = (
    "_render_complexity_section",
    "_render_coupling_section",
    "_render_density_section",
    "_render_reachability_section",
)


def _extract_referenced_row_columns() -> set[str]:
    """Scan the section-render functions' source for `row["Column"]` access.

    :return: The set of every column name referenced via `row["..."]` or
        `row['...']` across the four body-section render functions.
    """
    referenced: set[str] = set()
    pattern = re.compile(r"""row\[["']([^"']+)["']\]""")
    for name in _SECTION_FUNCTION_NAMES:
        func = getattr(drilldown, name)
        source = inspect.getsource(func)
        referenced.update(pattern.findall(source))
    return referenced


def test_referenced_columns_are_subset_of_verified_consolidated_columns() -> None:
    """Every `row["..."]` access in the section renderers is verified.

    Validates: Requirements 13.1, 8.7
    """
    referenced = _extract_referenced_row_columns()

    assert referenced, "expected at least one row[...] access to be found"
    assert referenced.issubset(_VERIFIED_CONSOLIDATED_COLUMNS)
    assert referenced.isdisjoint(_FORBIDDEN_COLUMNS)
