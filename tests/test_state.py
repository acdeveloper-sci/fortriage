"""Unit and property tests for :mod:`fortriage.state`.

Property 5 — New Analysis reset is complete
    Validates: Requirements 2.3, 2.4, 12.2

Unit tests — init_session_state idempotency
    Validates: Requirements 12.1, 12.3
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

from fortriage.state import _defaults, init_session_state, reset_session_state


# ── Helpers ─────────────────────────────────────────────────────────────────

_EXPECTED_DEFAULTS = _defaults()
"""Canonical defaults — used as the reference for assertions."""

_ALL_KEYS = set(_EXPECTED_DEFAULTS.keys())


def _fresh_defaults() -> dict:
    """Get a fresh copy of documented defaults (independent mutable containers)."""
    return _defaults()


# ── Hypothesis strategies for arbitrary session_state values ────────────────

_arbitrary_pipeline_result = st.one_of(
    st.none(), st.just(MagicMock(name="PipelineResult"))
)
_arbitrary_bool = st.booleans()
_arbitrary_view = st.sampled_from(
    ["overview", "drilldown", "executive_summary", "report_explorer"]
)
_arbitrary_unit = st.one_of(
    st.none(), st.tuples(st.text(min_size=1), st.text(min_size=1))
)
_arbitrary_search = st.text(max_size=50)
_arbitrary_type_filter = st.sampled_from(
    ["ALL", "SUBROUTINE", "FUNCTION", "PROGRAM", "MODULE"]
)
_arbitrary_tier_filter = st.sampled_from(
    ["ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW", "DEAD_CODE"]
)
_arbitrary_overview_filters = st.fixed_dictionaries(
    {
        "search": _arbitrary_search,
        "type": _arbitrary_type_filter,
        "tier": _arbitrary_tier_filter,
    }
)
_arbitrary_excluded = st.frozensets(st.text(min_size=1, max_size=30), max_size=10).map(
    set
)
_arbitrary_tab = st.sampled_from(["migration_strategy", "common_coupling", "clones"])
_arbitrary_run_id = st.one_of(st.none(), st.text(min_size=1, max_size=20))
_arbitrary_modal_unit = st.one_of(
    st.none(), st.tuples(st.text(min_size=1), st.text(min_size=1))
)
_arbitrary_reset_token = st.integers(min_value=0, max_value=1000)
_arbitrary_zip_identity = st.one_of(
    st.none(), st.tuples(st.text(min_size=1, max_size=30), st.integers(min_value=0))
)

_arbitrary_session_state = st.fixed_dictionaries(
    {
        "pipeline_result": _arbitrary_pipeline_result,
        "analysis_in_progress": _arbitrary_bool,
        "current_view": _arbitrary_view,
        "selected_unit": _arbitrary_unit,
        "overview_filters": _arbitrary_overview_filters,
        "excluded_filenames": _arbitrary_excluded,
        "report_explorer_tab": _arbitrary_tab,
        "last_run_completed_at": st.one_of(st.none(), st.just("2025-01-01 12:00:00")),
        "run_id": _arbitrary_run_id,
        "modal_unit": _arbitrary_modal_unit,
        "overview_table_reset_token": _arbitrary_reset_token,
        "uploader_reset_token": _arbitrary_reset_token,
        "last_zip_identity": _arbitrary_zip_identity,
    }
)


# ── Property 5: New Analysis reset is complete ──────────────────────────────


@given(prior_state=_arbitrary_session_state)
@settings(max_examples=200)
def test_property5_reset_restores_all_keys_to_defaults(prior_state: dict) -> None:
    """After reset_session_state(), every key equals its documented default.

    Property 5: New Analysis reset is complete.
    Validates: Requirements 2.3, 2.4, 12.2.
    """
    fake_session = dict(prior_state)

    with patch("fortriage.state.st") as mock_st:
        mock_st.session_state = fake_session
        reset_session_state()

    expected = _fresh_defaults()
    for key in _ALL_KEYS:
        actual = fake_session[key]
        default = expected[key]
        if isinstance(default, dict):
            assert actual == default, f"{key}: {actual!r} != {default!r}"
        elif isinstance(default, set):
            assert actual == default, f"{key}: {actual!r} != {default!r}"
        else:
            assert actual == default, f"{key}: {actual!r} != {default!r}"


@given(prior_state=_arbitrary_session_state)
@settings(max_examples=200)
def test_property5_reset_covers_all_documented_keys(prior_state: dict) -> None:
    """reset_session_state() touches every documented key (no key forgotten).

    Property 5 corollary: the key set after reset exactly equals the
    documented key set — nothing extra, nothing missing.
    """
    fake_session = dict(prior_state)

    with patch("fortriage.state.st") as mock_st:
        mock_st.session_state = fake_session
        reset_session_state()

    assert set(fake_session.keys()) == _ALL_KEYS


# ── Unit tests: init_session_state idempotency ──────────────────────────────


def test_init_sets_all_defaults_on_empty_session() -> None:
    """On an empty session_state, init_session_state sets every documented default.

    Validates: Requirement 12.1.
    """
    fake_session: dict = {}

    with patch("fortriage.state.st") as mock_st:
        mock_st.session_state = fake_session
        init_session_state()

    expected = _fresh_defaults()
    for key in _ALL_KEYS:
        assert key in fake_session, f"Key '{key}' missing after init"
        actual = fake_session[key]
        default = expected[key]
        assert actual == default, f"{key}: {actual!r} != {default!r}"


def test_init_does_not_overwrite_existing_values() -> None:
    """Keys already present with non-default values are left untouched.

    Validates: Requirement 12.3.
    """
    custom_values = {
        "pipeline_result": MagicMock(name="ExistingResult"),
        "analysis_in_progress": True,
        "current_view": "drilldown",
        "selected_unit": ("file.f90", "MY_UNIT"),
        "overview_filters": {"search": "calc", "type": "FUNCTION", "tier": "HIGH"},
        "excluded_filenames": {"old.f90", "skip.f90"},
        "report_explorer_tab": "clones",
        "last_run_completed_at": "2025-06-15 10:30:00",
        "run_id": "run_0042",
        "modal_unit": ("utils.f90", "HELPER"),
        "overview_table_reset_token": 7,
        "uploader_reset_token": 3,
        "last_zip_identity": ("corpus.zip", 4096),
    }
    fake_session = dict(custom_values)

    with patch("fortriage.state.st") as mock_st:
        mock_st.session_state = fake_session
        init_session_state()

    # Every value must remain exactly as set before init
    for key, expected in custom_values.items():
        assert fake_session[key] is expected or fake_session[key] == expected, (
            f"{key}: was overwritten to {fake_session[key]!r}"
        )


def test_init_sets_only_missing_keys_when_partial_session_exists() -> None:
    """When some keys are present and others are not, init fills only the gaps.

    Validates: Requirements 12.1, 12.3.
    """
    partial_session = {
        "pipeline_result": MagicMock(name="Existing"),
        "current_view": "report_explorer",
    }
    fake_session = dict(partial_session)

    with patch("fortriage.state.st") as mock_st:
        mock_st.session_state = fake_session
        init_session_state()

    # Pre-existing keys preserved
    assert fake_session["pipeline_result"] is partial_session["pipeline_result"]
    assert fake_session["current_view"] == "report_explorer"

    # Missing keys filled with defaults
    expected = _fresh_defaults()
    for key in _ALL_KEYS - set(partial_session.keys()):
        assert fake_session[key] == expected[key], (
            f"{key}: {fake_session[key]!r} != {expected[key]!r}"
        )
