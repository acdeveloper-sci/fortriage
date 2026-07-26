"""Property test: modal-to-Drilldown handoff selects the intended unit.

Property 6: Modal to Drill-down handoff selects the intended unit
    Validates: Requirements 7.3, 7.4

``fortriage/views/drilldown.py`` does not exist yet (task 9) — this test
validates the handoff side of Property 6 (Requirement 7.3) exhaustively:
clicking "Open full drill-down ->" inside ``open_unit_modal`` must set
``selected_unit`` to the exact ``(File, Unit)`` key shown in the modal and
set ``current_view`` to ``"drilldown"``, regardless of any previously
selected unit. The consumption side (Requirement 7.4 — Drilldown
pre-selecting its unit selector from ``selected_unit``) will be validated by
Drilldown's own test suite once task 9 implements
``_build_unit_options``/pre-selection logic.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st_hyp

# ``open_unit_modal`` is decorated with the REAL ``@st.dialog("Unit detail")``
# at import time (decorators execute at module load, before any per-test
# ``st`` mocking can take effect). Streamlit's real dialog decorator calls
# ``dialog.open()`` internally when the wrapped function is invoked, which
# raises ``StreamlitAPIException`` outside of a live script run — confirmed
# by running this test without the workaround below. To make
# ``open_unit_modal`` callable as a plain function in this test module, we
# patch ``streamlit.dialog`` to a no-op passthrough decorator *before*
# importing ``fortriage.components.unit_modal``, forcing a fresh import so
# the module-load-time decoration uses the patched version.
sys.modules.pop("fortriage.components.unit_modal", None)
with patch("streamlit.dialog", lambda *_a, **_kw: lambda f: f):
    from fortriage.components.unit_modal import open_unit_modal

# ── Fixture corpus ───────────────────────────────────────────────────────────
#
# A fixed corpus of (File, Unit) pairs, each with all eleven columns
# `open_unit_modal` reads from `report_prioritization.csv`.

_PRIORITIZATION_FIXTURE = pd.DataFrame(
    {
        "File": ["a.f90", "a.f90", "b.f90", "c.f90"],
        "Unit": ["sub_a", "func_b", "sub_c", "prog_d"],
        "Type": ["SUBROUTINE", "FUNCTION", "SUBROUTINE", "PROGRAM"],
        "Priority": ["LOW", "CRITICAL", "HIGH", "DEAD_CODE"],
        "Score": [15.0, 90.0, 40.0, 2.0],
        "CC": [3, 12, 7, 1],
        "Fan_In": [2, 5, 0, 1],
        "Pct_Legacy": [10.0, 80.0, 45.0, 0.0],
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

_ALL_PAIRS = list(zip(_PRIORITIZATION_FIXTURE["File"], _PRIORITIZATION_FIXTURE["Unit"]))


def _make_columns(spec):
    """Mimic ``st.columns`` for both the header ([4, 1]) and grid (3) calls."""
    count = spec if isinstance(spec, int) else len(spec)
    return [MagicMock() for _ in range(count)]


class _FakeSessionState(SimpleNamespace):
    """Attribute-access fake for ``st.session_state`` that also supports ``.get``.

    ``open_unit_modal`` reads ``pipeline_result`` via
    ``st.session_state.get("pipeline_result")`` (dict-style) but writes
    ``selected_unit``/``current_view`` via attribute access, so the fake
    needs to support both.
    """

    def get(self, key, default=None):
        return getattr(self, key, default)


@given(
    pair=st_hyp.sampled_from(_ALL_PAIRS),
    prior_selection=st_hyp.one_of(
        st_hyp.none(),
        st_hyp.sampled_from(_ALL_PAIRS),
    ),
    prior_view=st_hyp.sampled_from(
        ["overview", "drilldown", "executive_summary", None]
    ),
)
@settings(max_examples=100, deadline=None)
def test_open_full_drilldown_selects_the_intended_unit(
    pair: tuple[str, str],
    prior_selection: tuple[str, str] | None,
    prior_view: str | None,
) -> None:
    """Clicking "Open full drill-down ->" overwrites the prior selection.

    Regardless of what ``selected_unit``/``current_view`` held before the
    click, after the click they must equal exactly the ``(file, unit)`` pair
    shown in the modal and ``"drilldown"`` respectively — never merged with,
    nor influenced by, the prior value.

    Validates: Requirements 7.3, 7.4 (handoff side only; see module docstring).
    """
    file, unit = pair
    fake_result = MagicMock(name="PipelineResult")
    fake_result.prioritization = _PRIORITIZATION_FIXTURE

    fake_state = _FakeSessionState(
        pipeline_result=fake_result,
        selected_unit=prior_selection,
        current_view=prior_view,
    )

    with patch("fortriage.components.unit_modal.st") as mock_st:
        mock_st.session_state = fake_state
        mock_st.columns.side_effect = _make_columns
        # First button call is "Close" (must not trigger handoff), second is
        # "Open full drill-down ->" (must trigger handoff).
        mock_st.button.side_effect = [False, True]

        open_unit_modal(file, unit)

    assert fake_state.selected_unit == (file, unit)
    assert fake_state.current_view == "drilldown"


# ── "Close" button bug fix ───────────────────────────────────────────────────
#
# `st.dataframe(..., on_select="rerun")` persists its row selection across
# reruns until the widget itself is recreated under a new key. Without
# bumping `state.overview_table_reset_token` on "Close", the rerun it
# triggers re-renders the Overview table with the same row still selected,
# which immediately reopens this same dialog — making "Close" appear to do
# nothing.


def test_close_button_bumps_overview_table_reset_token_and_reruns() -> None:
    """Clicking "Close" increments `overview_table_reset_token` and reruns.

    This forces `views/overview.py::_render_table` to recreate the
    `st.dataframe` widget under a new `key=`, clearing its persisted row
    selection so the modal does not immediately reopen.
    """
    fake_result = MagicMock(name="PipelineResult")
    fake_result.prioritization = _PRIORITIZATION_FIXTURE
    fake_state = _FakeSessionState(
        pipeline_result=fake_result,
        overview_table_reset_token=0,
    )

    with patch("fortriage.components.unit_modal.st") as mock_st:
        mock_st.session_state = fake_state
        mock_st.columns.side_effect = _make_columns
        # First button call is "Close" -> return True to simulate the click.
        mock_st.button.side_effect = [True, False]

        open_unit_modal("a.f90", "sub_a")

    assert fake_state.overview_table_reset_token == 1
    mock_st.rerun.assert_called_once()


def test_open_full_drilldown_does_not_touch_reset_token() -> None:
    """Clicking "Open full drill-down ->" leaves the reset token untouched.

    Only "Close" needs to clear the table's persisted selection — the
    drill-down handoff navigates away from Overview entirely.
    """
    fake_result = MagicMock(name="PipelineResult")
    fake_result.prioritization = _PRIORITIZATION_FIXTURE
    fake_state = _FakeSessionState(
        pipeline_result=fake_result,
        overview_table_reset_token=0,
        selected_unit=None,
        current_view="overview",
    )

    with patch("fortriage.components.unit_modal.st") as mock_st:
        mock_st.session_state = fake_state
        mock_st.columns.side_effect = _make_columns
        # First button call is "Close" -> False; second is "Open full
        # drill-down ->" -> True.
        mock_st.button.side_effect = [False, True]

        open_unit_modal("a.f90", "sub_a")

    assert fake_state.overview_table_reset_token == 0
    assert fake_state.selected_unit == ("a.f90", "sub_a")
    assert fake_state.current_view == "drilldown"
