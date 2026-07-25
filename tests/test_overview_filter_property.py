"""Property test: filter combination narrows the visible set, never replaces it.

Property 1: Filter combination narrows, never replaces
    Validates: Requirements 6.2, 6.3, 6.4

For any Overview table filter state ``(search, type, tier)``, the visible
row set equals the intersection of the three individual predicates.
Relaxing any one filter back to its default (``""``, ``"ALL"``, ``"ALL"``)
can only add rows back, never remove additional rows.

``_filter_table`` is a pure function (DataFrame + 3 strings -> DataFrame),
so this property is tested by calling it directly, with no Streamlit
mocking required.
"""

from __future__ import annotations

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st_hyp

from fortriage.config import TIER_ORDER
from fortriage.views.overview import _filter_table

# ── Fixture corpus ───────────────────────────────────────────────────────────
#
# A fixed corpus with deliberate overlap in `Unit`/`File` substrings (e.g.
# "sub_a" / "sub_calc", "utils.f90" / "utils_copy.f90") so that a small,
# sampled set of search terms meaningfully exercises partial matches rather
# than mostly missing everything.

_PRIORITIZATION_FIXTURE = pd.DataFrame(
    {
        "File": [
            "utils.f90",
            "utils_copy.f90",
            "main.f90",
            "main.f90",
            "legacy.f90",
            "legacy.f90",
            "calc.f90",
            "calc.f90",
        ],
        "Unit": [
            "calc_growth",
            "calc_growth",
            "sub_a",
            "func_b",
            "sub_legacy",
            "prog_main",
            "sub_calc",
            "func_calc2",
        ],
        "Type": [
            "FUNCTION",
            "FUNCTION",
            "SUBROUTINE",
            "FUNCTION",
            "SUBROUTINE",
            "PROGRAM",
            "SUBROUTINE",
            "FUNCTION",
        ],
        "CC": [3, 5, 7, 2, 9, 1, 4, 6],
        "Fan_In": [2, 1, 0, 3, 5, 0, 2, 1],
        "Pct_Legacy": [10.0, 80.0, 0.0, 45.0, 90.0, 0.0, 20.0, 60.0],
        "Score": [15.0, 90.0, 5.0, 40.0, 95.0, 2.0, 25.0, 55.0],
        "Priority": [
            "LOW",
            "CRITICAL",
            "DEAD_CODE",
            "HIGH",
            "CRITICAL",
            "DEAD_CODE",
            "MEDIUM",
            "HIGH",
        ],
        "Reachability_Status": [
            "REACHABLE",
            "REACHABLE",
            "UNREACHABLE",
            "REACHABLE",
            "REACHABLE",
            "ENTRY_POINT",
            "UNREACHABLE",
            "REACHABLE",
        ],
        "Clone_Status": [
            "SIMILAR",
            "SIMILAR",
            "UNIQUE",
            "UNIQUE",
            "UNIQUE",
            "UNIQUE",
            "UNIQUE",
            "UNIQUE",
        ],
        "Strategy": [
            "REWRITE",
            "REWRITE",
            "RETIRE",
            "WRAP",
            "REWRITE",
            "RETIRE",
            "WRAP",
            "WRAP",
        ],
    }
)

_TYPE_OPTIONS = ["ALL", *sorted(_PRIORITIZATION_FIXTURE["Type"].unique())]
_TIER_OPTIONS = ["ALL", *TIER_ORDER]
_SEARCH_OPTIONS = ["", "a", "sub", "calc", "legacy", "xyz_no_match"]


def _expected_masks(search: str, type_filter: str, tier_filter: str):
    """Independently compute the three predicate masks, mirroring
    ``_filter_table``'s exact semantics (case-insensitive substring on
    ``Unit`` OR ``File``; exact match on ``Type``/``Priority`` with
    ``"ALL"`` as a pass-through).
    """
    if search:
        search_lower = search.lower()
        search_mask = _PRIORITIZATION_FIXTURE["Unit"].str.lower().str.contains(
            search_lower, regex=False
        ) | _PRIORITIZATION_FIXTURE["File"].str.lower().str.contains(
            search_lower, regex=False
        )
    else:
        search_mask = pd.Series(True, index=_PRIORITIZATION_FIXTURE.index)

    if type_filter == "ALL":
        type_mask = pd.Series(True, index=_PRIORITIZATION_FIXTURE.index)
    else:
        type_mask = _PRIORITIZATION_FIXTURE["Type"] == type_filter

    if tier_filter == "ALL":
        tier_mask = pd.Series(True, index=_PRIORITIZATION_FIXTURE.index)
    else:
        tier_mask = _PRIORITIZATION_FIXTURE["Priority"] == tier_filter

    return search_mask, type_mask, tier_mask


@given(
    search=st_hyp.sampled_from(_SEARCH_OPTIONS),
    type_filter=st_hyp.sampled_from(_TYPE_OPTIONS),
    tier_filter=st_hyp.sampled_from(_TIER_OPTIONS),
)
@settings(max_examples=100)
def test_filter_combination_equals_intersection_of_predicates(
    search: str, type_filter: str, tier_filter: str
) -> None:
    """The visible set always equals the intersection of the 3 predicates.

    Validates: Requirements 6.2
    """
    result = _filter_table(_PRIORITIZATION_FIXTURE, search, type_filter, tier_filter)

    search_mask, type_mask, tier_mask = _expected_masks(
        search, type_filter, tier_filter
    )
    expected = _PRIORITIZATION_FIXTURE[search_mask & type_mask & tier_mask]

    assert set(result.index) == set(expected.index)


@given(
    search=st_hyp.sampled_from(_SEARCH_OPTIONS),
    type_filter=st_hyp.sampled_from(_TYPE_OPTIONS),
    tier_filter=st_hyp.sampled_from(_TIER_OPTIONS),
    relax=st_hyp.sampled_from(["search", "type", "tier"]),
)
@settings(max_examples=100)
def test_relaxing_one_filter_only_adds_rows_back(
    search: str, type_filter: str, tier_filter: str, relax: str
) -> None:
    """Relaxing exactly one filter to its default only adds rows back; it
    never hides a row that was already visible under the other two
    filters.

    Validates: Requirements 6.3, 6.4
    """
    original = _filter_table(_PRIORITIZATION_FIXTURE, search, type_filter, tier_filter)

    relaxed_search, relaxed_type, relaxed_tier = search, type_filter, tier_filter
    if relax == "search":
        relaxed_search = ""
    elif relax == "type":
        relaxed_type = "ALL"
    else:
        relaxed_tier = "ALL"

    relaxed = _filter_table(
        _PRIORITIZATION_FIXTURE, relaxed_search, relaxed_type, relaxed_tier
    )

    # Every row visible before relaxing is still visible after relaxing.
    assert set(original.index) <= set(relaxed.index)


def test_relaxing_narrows_widens_concrete_example() -> None:
    """Concrete example: relaxing search, then type, then tier from a fully
    non-default combination monotonically widens the visible set.

    Validates: Requirements 6.3, 6.4
    """
    search, type_filter, tier_filter = "calc", "FUNCTION", "HIGH"

    original = _filter_table(_PRIORITIZATION_FIXTURE, search, type_filter, tier_filter)
    relax_search = _filter_table(_PRIORITIZATION_FIXTURE, "", type_filter, tier_filter)
    relax_type = _filter_table(_PRIORITIZATION_FIXTURE, search, "ALL", tier_filter)
    relax_tier = _filter_table(_PRIORITIZATION_FIXTURE, search, type_filter, "ALL")

    assert set(original.index) <= set(relax_search.index)
    assert set(original.index) <= set(relax_type.index)
    assert set(original.index) <= set(relax_tier.index)
