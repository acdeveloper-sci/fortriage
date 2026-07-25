"""Unit tests for :mod:`fortriage.views.overview`'s run-analysis handler.

Property 9: Run analysis cannot be invoked concurrently for the same run
    Validates: Requirements 4.4, 4.6, 4.7, 4.8

Covers the ``_run_analysis`` exit-path contract (success, ``PipelineError``,
``FileNotFoundError``) and the UI-level concurrent-click guard wired in
``_render_empty`` (the ``disabled=`` kwarg passed to ``st.button``).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fortriage.pipeline import PipelineError
from fortriage.uploads import StagedFile
from fortriage.views.overview import _render_empty, _run_analysis

# ── Helpers ───────────────────────────────────────────────────────────────


def _fake_session_state(**overrides) -> SimpleNamespace:
    """Build a lightweight attribute-access fake for ``st.session_state``.

    ``overview.py`` only uses attribute access (``st.session_state.foo``),
    so a ``SimpleNamespace`` populated with the keys the module touches is
    sufficient — no need to fully emulate Streamlit's dict-like behavior.
    """
    base = {
        "pipeline_result": None,
        "analysis_in_progress": False,
        "last_run_completed_at": None,
        "run_id": None,
        "excluded_filenames": set(),
    }
    base.update(overrides)
    return SimpleNamespace(**base)


# ── Success path ────────────────────────────────────────────────────────────


def test_run_analysis_success_clears_flag_and_stores_results() -> None:
    """After a successful run, the flag clears and results are stored.

    Validates: Requirements 4.4, 4.6, 4.8.
    """
    fake_state = _fake_session_state()
    fake_result = MagicMock(name="PipelineResult")
    staged_files = [StagedFile(name="main.f90", data=b"program main\nend\n")]

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch(
            "fortriage.views.overview.run_pipeline", return_value=fake_result
        ) as mock_run_pipeline,
    ):
        mock_st.session_state = fake_state

        _run_analysis(staged_files)

    assert fake_state.analysis_in_progress is False
    assert fake_state.pipeline_result is fake_result
    assert fake_state.last_run_completed_at is not None
    assert fake_state.run_id is not None
    mock_run_pipeline.assert_called_once()


# ── PipelineError exit path ─────────────────────────────────────────────────


def test_run_analysis_pipeline_error_clears_flag_and_leaves_result_unset() -> None:
    """A PipelineError from run_pipeline still clears the in-progress flag.

    ``pipeline_result`` is left at whatever it was before the call.

    Validates: Requirements 4.4, 4.7.
    """
    fake_state = _fake_session_state()

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch(
            "fortriage.views.overview.run_pipeline",
            side_effect=PipelineError("forti4d exited with code 1."),
        ),
    ):
        mock_st.session_state = fake_state

        _run_analysis([])

    assert fake_state.analysis_in_progress is False
    assert fake_state.pipeline_result is None


# ── FileNotFoundError exit path ──────────────────────────────────────────────


def test_run_analysis_file_not_found_clears_flag_and_leaves_result_unset() -> None:
    """A FileNotFoundError from run_pipeline still clears the in-progress flag.

    ``pipeline_result`` is left at whatever it was before the call.

    Validates: Requirements 4.4, 4.7, 4.8.
    """
    fake_state = _fake_session_state()

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch(
            "fortriage.views.overview.run_pipeline",
            side_effect=FileNotFoundError(
                "Expected pipeline output not found: report_clones.csv"
            ),
        ),
    ):
        mock_st.session_state = fake_state

        _run_analysis([])

    assert fake_state.analysis_in_progress is False
    assert fake_state.pipeline_result is None


# ── Core of Property 9: flag is True for the duration of the call ──────────


def test_analysis_in_progress_is_true_during_run_pipeline_call() -> None:
    """``analysis_in_progress`` is ``True`` while ``run_pipeline`` executes.

    A side-effect function on the mocked ``run_pipeline`` captures the
    flag's value at the moment it is invoked, directly verifying it was
    set to ``True`` before the call (and confirming it returns to ``False``
    afterward).

    Validates: Requirements 4.4, 4.6.
    """
    fake_state = _fake_session_state()
    observed_during_call: dict[str, bool] = {}

    def _capture_flag_and_return(*_args, **_kwargs) -> MagicMock:
        observed_during_call["in_progress"] = fake_state.analysis_in_progress
        return MagicMock(name="PipelineResult")

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch(
            "fortriage.views.overview.run_pipeline",
            side_effect=_capture_flag_and_return,
        ),
    ):
        mock_st.session_state = fake_state

        _run_analysis([])

    assert observed_during_call["in_progress"] is True
    assert fake_state.analysis_in_progress is False


# ── Concurrent-click guard (UI-level wiring) ────────────────────────────────
#
# The actual guarantee that a click cannot invoke run_pipeline a second time
# comes from Streamlit's own disabled-button semantics (a disabled button
# cannot report a click), which cannot be fully simulated without a live
# Streamlit runtime. What CAN be verified here, with `st` fully mocked, is
# that `_render_empty` wires `disabled=` to the current
# `analysis_in_progress` value — i.e. the UI-level guard is correctly
# connected to the session flag. This is a narrower guarantee than "clicking
# truly does nothing"; that final mile is Streamlit's responsibility.


def test_render_empty_disables_run_button_while_analysis_in_progress() -> None:
    """`st.button("Run analysis", ...)` is called with `disabled=True`.

    ...when ``state.analysis_in_progress`` is already ``True``.

    Validates: Requirements 4.4.
    """
    fake_state = _fake_session_state(analysis_in_progress=True)

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
        patch("fortriage.views.overview.folder_picker") as mock_folder_picker,
        patch("fortriage.views.overview.run_pipeline") as mock_run_pipeline,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_folder_picker.render.return_value = None
        mock_uploads.merge_upload_sources.return_value = []
        # Even if st.button is mocked to report a "click" while disabled,
        # _run_analysis must not be invoked a second time in a real click
        # scenario — but here we assert the wiring itself is correct.
        mock_st.button.return_value = False

        _render_empty()

    _, kwargs = mock_st.button.call_args
    assert kwargs.get("disabled") is True
    mock_run_pipeline.assert_not_called()


def test_render_empty_enables_run_button_when_no_analysis_in_progress() -> None:
    """`st.button("Run analysis", ...)` is called with `disabled=False`.

    ...when ``state.analysis_in_progress`` is ``False``.

    Validates: Requirements 4.4.
    """
    fake_state = _fake_session_state(analysis_in_progress=False)

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
        patch("fortriage.views.overview.folder_picker") as mock_folder_picker,
        patch("fortriage.views.overview.run_pipeline") as mock_run_pipeline,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_folder_picker.render.return_value = None
        mock_uploads.merge_upload_sources.return_value = []
        mock_st.button.return_value = False

        _render_empty()

    _, kwargs = mock_st.button.call_args
    assert kwargs.get("disabled") is False
    mock_run_pipeline.assert_not_called()
