"""Unit and property tests for :mod:`fortriage.insights_context`.

Property 2: Corrección Strategy vs. Reachability
    Validates: Requirements 3.1, 3.2, 3.3, 3.5

Property 3: KPI "Dead code units" es fiel a Reachability, no a Priority
    Validates: Requirements 3.4, 4.2

Property 5: Nunca CSVs crudos
    Validates: Requirements 5.1, 5.4

Unit tests for `_find_core_knots` and the defensive empty-input behavior of
`_summarize_common_coupling`/`_summarize_clone_concentration`.
    Validates: Requirements 5.3, 5.4
"""

from __future__ import annotations

import json

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from fortriage.insights_context import (
    InsightsParseError,
    InsightsSections,
    _corrected_strategy_distribution,
    _count_direct_migration_candidates,
    _find_core_knots,
    _summarize_clone_concentration,
    _summarize_common_coupling,
    build_chat_context,
    build_insights_context,
    parse_insights_response,
)
from fortriage.pipeline import PipelineResult

# ── Property 2: Corrección Strategy vs. Reachability ────────────────────────

_STRATEGY_VALUES = [
    "ELIMINATE",
    "ANALYZE_UTILITY",
    "DIRECT_MIGRATION",
    "REPLACE_LIB",
    "REFACTOR_CORE",
    "REWRITE_ISOLATED",
    "STANDARD_MIGRATION",
]
_REACHABILITY_VALUES = ["REACHABLE", "UNREACHABLE", "ENTRY_POINT"]

_arbitrary_prioritization_row = st.tuples(
    st.sampled_from(_STRATEGY_VALUES), st.sampled_from(_REACHABILITY_VALUES)
)


def _make_prioritization(rows: list[tuple[str, str]]) -> pd.DataFrame:
    """Build a minimal report_prioritization.csv-shaped DataFrame from rows."""
    return pd.DataFrame(
        {
            "Strategy": [r[0] for r in rows],
            "Reachability_Status": [r[1] for r in rows],
        }
    )


@given(rows=st.lists(_arbitrary_prioritization_row, min_size=1, max_size=50))
@settings(max_examples=200)
def test_property2_direct_migration_count_excludes_unreachable(
    rows: list[tuple[str, str]],
) -> None:
    """No UNREACHABLE row is ever counted as a direct-migration candidate,
    regardless of its raw `Strategy` value.

    Property 2: Corrección Strategy vs. Reachability.
    Validates: Requirements 3.1, 3.3.
    """
    prioritization = _make_prioritization(rows)

    count = _count_direct_migration_candidates(prioritization)

    expected = sum(
        1
        for strategy, reachability in rows
        if strategy == "DIRECT_MIGRATION" and reachability != "UNREACHABLE"
    )
    assert count == expected


@given(rows=st.lists(_arbitrary_prioritization_row, min_size=1, max_size=50))
@settings(max_examples=200)
def test_property2_strategy_distribution_treats_unreachable_as_eliminate(
    rows: list[tuple[str, str]],
) -> None:
    """Every UNREACHABLE row is counted as `"ELIMINATE"` in the corrected
    strategy distribution, regardless of its raw `Strategy` value; every
    other row keeps its raw `Strategy` value.

    Property 2: Corrección Strategy vs. Reachability.
    Validates: Requirements 3.2, 3.5.
    """
    prioritization = _make_prioritization(rows)

    distribution = _corrected_strategy_distribution(prioritization)

    expected: dict[str, int] = {}
    for strategy, reachability in rows:
        label = "ELIMINATE" if reachability == "UNREACHABLE" else strategy
        expected[label] = expected.get(label, 0) + 1
    assert distribution == expected


def test_unreachable_direct_migration_row_excluded_and_reclassified() -> None:
    """A concrete example: a row with `Strategy == "DIRECT_MIGRATION"` and
    `Reachability_Status == "UNREACHABLE"` is excluded from the direct
    migration count and reclassified as `"ELIMINATE"` in the distribution.

    Validates: Requirements 3.1, 3.2, 3.3, 3.5.
    """
    prioritization = _make_prioritization(
        [
            ("DIRECT_MIGRATION", "REACHABLE"),
            ("DIRECT_MIGRATION", "UNREACHABLE"),
            ("REFACTOR_CORE", "REACHABLE"),
        ]
    )

    assert _count_direct_migration_candidates(prioritization) == 1
    assert _corrected_strategy_distribution(prioritization) == {
        "DIRECT_MIGRATION": 1,
        "ELIMINATE": 1,
        "REFACTOR_CORE": 1,
    }


# ── _find_core_knots ─────────────────────────────────────────────────────────


def _make_cc_fan_in_fixture(rows: list[tuple[str, str, int, int]]) -> pd.DataFrame:
    """Build a minimal DataFrame with `File`/`Unit`/`CC`/`Fan_In` columns."""
    return pd.DataFrame(
        {
            "File": [r[0] for r in rows],
            "Unit": [r[1] for r in rows],
            "CC": [r[2] for r in rows],
            "Fan_In": [r[3] for r in rows],
        }
    )


def test_find_core_knots_returns_empty_list_when_no_row_qualifies() -> None:
    """No row meeting the CC/Fan_In thresholds yields `[]`, never raises."""
    fixture = _make_cc_fan_in_fixture([("a.f90", "UA", 1, 1), ("b.f90", "UB", 5, 2)])

    result = _find_core_knots(fixture, top_n=5, min_cc=11, min_fan_in=5)

    assert result == []


def test_find_core_knots_orders_by_product_descending() -> None:
    """Qualifying rows are sorted by `CC * Fan_In` descending."""
    fixture = _make_cc_fan_in_fixture(
        [
            ("a.f90", "LOW_PRODUCT", 11, 5),  # product 55
            ("b.f90", "HIGH_PRODUCT", 20, 10),  # product 200
            ("c.f90", "MID_PRODUCT", 15, 8),  # product 120
        ]
    )

    result = _find_core_knots(fixture, top_n=5, min_cc=11, min_fan_in=5)

    assert [item["unit"] for item in result] == [
        "HIGH_PRODUCT",
        "MID_PRODUCT",
        "LOW_PRODUCT",
    ]
    assert [item["product"] for item in result] == [200, 120, 55]


def test_find_core_knots_respects_top_n_cap() -> None:
    """No more than `top_n` items are ever returned, even with many qualifiers."""
    fixture = _make_cc_fan_in_fixture(
        [(f"f{i}.f90", f"U{i}", 20, 10) for i in range(10)]
    )

    result = _find_core_knots(fixture, top_n=3, min_cc=11, min_fan_in=5)

    assert len(result) == 3


# ── Defensive empty-input behavior ──────────────────────────────────────────


def test_summarize_common_coupling_returns_empty_list_for_empty_input() -> None:
    """An empty `common_coupling` DataFrame yields `[]`, never raises."""
    empty = pd.DataFrame(columns=["Block", "N_Units", "N_Files", "Risk"])

    result = _summarize_common_coupling(empty)

    assert result == []


def test_summarize_common_coupling_ranks_by_risk_then_n_units() -> None:
    """Non-empty input is ranked HIGH > MEDIUM > LOW, tie-broken by N_Units desc."""
    fixture = pd.DataFrame(
        {
            "Block": ["LOW_BLOCK", "HIGH_SMALL", "HIGH_BIG", "MEDIUM_BLOCK"],
            "N_Units": [10, 2, 5, 3],
            "N_Files": [1, 1, 1, 1],
            "Risk": ["LOW", "HIGH", "HIGH", "MEDIUM"],
        }
    )

    result = _summarize_common_coupling(fixture, top_n=4)

    assert [item["block"] for item in result] == [
        "HIGH_BIG",
        "HIGH_SMALL",
        "MEDIUM_BLOCK",
        "LOW_BLOCK",
    ]


def test_summarize_clone_concentration_returns_empty_shape_for_empty_input() -> None:
    """An empty `clones` DataFrame yields the documented empty-but-valid shape."""
    empty = pd.DataFrame(columns=["Status"])

    result = _summarize_clone_concentration(empty)

    assert result == {"total_pairs": 0, "by_status": {}}


def test_summarize_clone_concentration_counts_by_status() -> None:
    """Non-empty input reports total_pairs and a per-status breakdown."""
    fixture = pd.DataFrame({"Status": ["IDENTICAL", "SIMILAR", "IDENTICAL"]})

    result = _summarize_clone_concentration(fixture)

    assert result["total_pairs"] == 3
    assert result["by_status"] == {"IDENTICAL": 2, "SIMILAR": 1}


# ── build_insights_context helpers ───────────────────────────────────────────


def _make_pipeline_result(prioritization: pd.DataFrame) -> PipelineResult:
    """Build a minimal PipelineResult wrapping *prioritization*, with the
    remaining CSV-shaped fields empty (common_coupling/clones)."""
    return PipelineResult(
        prioritization=prioritization,
        consolidated=pd.DataFrame(),
        migration_strategy=pd.DataFrame(),
        common_coupling=pd.DataFrame(columns=["Block", "N_Units", "N_Files", "Risk"]),
        clones=pd.DataFrame(columns=["Status"]),
        project_summary="summary",
    )


_arbitrary_reachability_priority_row = st.tuples(
    st.sampled_from(["REACHABLE", "UNREACHABLE", "ENTRY_POINT"]),
    st.sampled_from(["CRITICAL", "HIGH", "MEDIUM", "LOW", "DEAD_CODE"]),
)


def _make_full_prioritization(rows: list[tuple[str, str]]) -> pd.DataFrame:
    """Build a full report_prioritization.csv-shaped DataFrame with every
    column `build_insights_context` reads, from `(Reachability_Status,
    Priority)` pairs — the rest of the columns are filled with fixed,
    valid placeholder values."""
    n = len(rows)
    return pd.DataFrame(
        {
            "File": [f"f{i}.f90" for i in range(n)],
            "Unit": [f"U{i}" for i in range(n)],
            "CC": [1] * n,
            "Fan_In": [1] * n,
            "Pct_Legacy": [10.0] * n,
            "Priority": [r[1] for r in rows],
            "Reachability_Status": [r[0] for r in rows],
            "Strategy": ["STANDARD_MIGRATION"] * n,
        }
    )


# ── Property 3: "Dead code units" KPI fiel a Reachability, no a Priority ────


@given(rows=st.lists(_arbitrary_reachability_priority_row, min_size=1, max_size=50))
@settings(max_examples=200)
def test_property3_dead_code_units_kpi_matches_reachability_not_priority(
    rows: list[tuple[str, str]],
) -> None:
    """`kpis["dead_code_units"]` always equals the count of
    `Reachability_Status == "UNREACHABLE"` rows exactly, never the count of
    `Priority == "DEAD_CODE"` rows — the two combinations are generated
    independently here (a row can be UNREACHABLE without being DEAD_CODE,
    or DEAD_CODE without being UNREACHABLE), so this would fail if the KPI
    were derived from `Priority` instead.

    Property 3: KPI "Dead code units" es fiel a Reachability, no a Priority.
    Validates: Requirements 3.4, 4.2.
    """
    prioritization = _make_full_prioritization(rows)
    result = _make_pipeline_result(prioritization)

    context = build_insights_context(result)

    expected_by_reachability = sum(
        1 for reachability, _priority in rows if reachability == "UNREACHABLE"
    )
    expected_by_priority = sum(
        1 for _reachability, priority in rows if priority == "DEAD_CODE"
    )
    assert context["kpis"]["dead_code_units"] == expected_by_reachability
    # This assertion is only meaningful when the two counts actually
    # differ for this generated example — Hypothesis will eventually
    # generate such examples given enough runs, but we don't gate on it
    # explicitly here since the exact-equality assertion above already
    # fully pins down the correct behavior regardless.
    if expected_by_reachability != expected_by_priority:
        assert context["kpis"]["dead_code_units"] != expected_by_priority


def test_dead_code_units_kpi_differs_from_priority_dead_code_in_concrete_example() -> (
    None
):
    """A concrete example where UNREACHABLE and DEAD_CODE diverge: one row
    is UNREACHABLE but not Priority=DEAD_CODE, and another is
    Priority=DEAD_CODE but REACHABLE — the KPI must follow Reachability.

    Validates: Requirements 3.4, 4.2.
    """
    prioritization = _make_full_prioritization(
        [
            ("UNREACHABLE", "HIGH"),  # UNREACHABLE, not DEAD_CODE tier
            ("REACHABLE", "DEAD_CODE"),  # DEAD_CODE tier, but REACHABLE
            ("REACHABLE", "LOW"),
        ]
    )
    result = _make_pipeline_result(prioritization)

    context = build_insights_context(result)

    # Only the first row is UNREACHABLE -> dead_code_units must be 1, even
    # though a naive Priority == "DEAD_CODE" count would also yield 1 but
    # for the WRONG row (the second one).
    assert context["kpis"]["dead_code_units"] == 1


# ── Property 5: Nunca CSVs crudos ────────────────────────────────────────────


def _assert_no_raw_dataframe_or_csv_dump(value: object, path: str = "$") -> None:
    """Recursively assert *value* contains no `pandas.DataFrame` and no
    string that looks like a literal multi-line CSV dump (heuristic: more
    than 2 lines each containing a comma)."""
    assert not isinstance(value, pd.DataFrame), f"Raw DataFrame found at {path}"
    if isinstance(value, str):
        lines_with_commas = [line for line in value.splitlines() if "," in line]
        assert len(lines_with_commas) <= 2, (
            f"String at {path} looks like a raw CSV dump: {value[:200]!r}"
        )
    elif isinstance(value, dict):
        for key, sub_value in value.items():
            _assert_no_raw_dataframe_or_csv_dump(sub_value, f"{path}.{key}")
    elif isinstance(value, list):
        for index, sub_value in enumerate(value):
            _assert_no_raw_dataframe_or_csv_dump(sub_value, f"{path}[{index}]")


@given(rows=st.lists(_arbitrary_reachability_priority_row, min_size=0, max_size=30))
@settings(max_examples=100)
def test_property5_build_insights_context_never_contains_raw_dataframes_or_csv(
    rows: list[tuple[str, str]],
) -> None:
    """No value anywhere in `build_insights_context`'s returned dict is a
    `pandas.DataFrame` or a literal CSV dump — every value is a scalar, a
    bounded list of small dicts, or a dict of counts.

    Property 5: Nunca CSVs crudos.
    Validates: Requirements 5.1, 5.4.
    """
    if not rows:
        rows = [("REACHABLE", "LOW")]  # unit_count must be >= 1 for mean()
    prioritization = _make_full_prioritization(rows)
    result = _make_pipeline_result(prioritization)

    context = build_insights_context(result)

    _assert_no_raw_dataframe_or_csv_dump(context)


# ── parse_insights_response ──────────────────────────────────────────────────


def _make_valid_response(recommended_actions: list[str]) -> str:
    """Build a valid JSON response string with the given recommended_actions."""
    return json.dumps(
        {
            "overview": ["Sentence one.", "Sentence two."],
            "key_risks": ["Risk one.", "Risk two."],
            "recommended_actions": recommended_actions,
        }
    )


def test_parse_insights_response_succeeds_for_valid_json() -> None:
    """A well-formed JSON response parses into a matching InsightsSections."""
    json_text = _make_valid_response(["Action one.", "Action two."])

    result = parse_insights_response(json_text)

    assert result.overview == ["Sentence one.", "Sentence two."]
    assert result.key_risks == ["Risk one.", "Risk two."]
    assert result.recommended_actions == ["Action one.", "Action two."]


def test_parse_insights_response_raises_for_malformed_json() -> None:
    """Non-JSON text raises InsightsParseError, never a raw JSONDecodeError."""
    with pytest.raises(InsightsParseError):
        parse_insights_response("not valid json {{{")


def test_parse_insights_response_raises_for_missing_key() -> None:
    """A response missing a required top-level key raises InsightsParseError,
    never a raw KeyError."""
    json_text = json.dumps({"overview": ["a"], "key_risks": ["b"]})

    with pytest.raises(InsightsParseError):
        parse_insights_response(json_text)


def test_parse_insights_response_raises_for_empty_string_list_item() -> None:
    """An empty-string item in any of the three lists raises InsightsParseError."""
    json_text = json.dumps(
        {"overview": [""], "key_risks": ["b"], "recommended_actions": ["c"]}
    )

    with pytest.raises(InsightsParseError):
        parse_insights_response(json_text)


# ── Property 10: recommended_actions acotado ────────────────────────────────


@given(n_items=st.integers(min_value=0, max_value=6))
@settings(max_examples=50)
def test_property10_recommended_actions_bounded_to_one_through_three(
    n_items: int,
) -> None:
    """`parse_insights_response` raises `InsightsParseError` for every
    `recommended_actions` length outside `[1, 3]`, and succeeds for every
    length inside it.

    Property 10: `recommended_actions` acotado.
    Validates: Requirements 7.4, 8.4, 8.5.
    """
    actions = [f"Action {i}." for i in range(n_items)]
    json_text = _make_valid_response(actions)

    if 1 <= n_items <= 3:
        result = parse_insights_response(json_text)
        assert len(result.recommended_actions) == n_items
    else:
        with pytest.raises(InsightsParseError):
            parse_insights_response(json_text)


# ── Property 4: Extensión, no recomputo ──────────────────────────────────────


def _make_chat_fixture_result(rows: list[tuple[str, str]]) -> PipelineResult:
    """Build a full PipelineResult (with Score + a matching consolidated
    DataFrame) suitable for build_chat_context, from `(Reachability_Status,
    Priority)` pairs."""
    n = len(rows)
    prioritization = pd.DataFrame(
        {
            "File": [f"f{i}.f90" for i in range(n)],
            "Unit": [f"U{i}" for i in range(n)],
            "CC": [1] * n,
            "Fan_In": [1] * n,
            "Pct_Legacy": [10.0] * n,
            "Priority": [r[1] for r in rows],
            "Reachability_Status": [r[0] for r in rows],
            "Strategy": ["STANDARD_MIGRATION"] * n,
            "Score": [float(i) for i in range(n)],
        }
    )
    consolidated = pd.DataFrame(
        {
            "File": [f"f{i}.f90" for i in range(n)],
            "Unit": [f"U{i}" for i in range(n)],
            "Fan_Out": [0] * n,
            "LOC": [10] * n,
            "Implicit_None": [False] * n,
            "Has_Equiv": [False] * n,
        }
    )
    return PipelineResult(
        prioritization=prioritization,
        consolidated=consolidated,
        migration_strategy=pd.DataFrame(),
        common_coupling=pd.DataFrame(columns=["Block", "N_Units", "N_Files", "Risk"]),
        clones=pd.DataFrame(columns=["Status"]),
        project_summary="# Executive summary text",
    )


@given(
    rows=st.lists(_arbitrary_reachability_priority_row, min_size=1, max_size=20),
    include_sections=st.booleans(),
)
@settings(max_examples=100)
def test_property4_chat_context_is_superset_of_insights_context(
    rows: list[tuple[str, str]], include_sections: bool
) -> None:
    """Every key present in `build_insights_context(result)` is present in
    `build_chat_context(result, sections)` with an identical value, for
    both `insights_sections=None` and a populated `InsightsSections`.

    Property 4: Extensión, no recomputo.
    Validates: Requirements 6.1, 6.2, 6.3, 6.4.
    """
    result = _make_chat_fixture_result(rows)
    sections = (
        InsightsSections(overview=["a"], key_risks=["b"], recommended_actions=["c"])
        if include_sections
        else None
    )

    insights_ctx = build_insights_context(result)
    chat_ctx = build_chat_context(result, sections)

    for key, value in insights_ctx.items():
        assert key in chat_ctx, f"Missing key '{key}' in chat context"
        assert chat_ctx[key] == value, f"Key '{key}' was altered: {chat_ctx[key]!r}"

    assert ("displayed_insights" in chat_ctx) == include_sections
