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
from fortriage.views.overview import (
    _ROTATING_STATUS_MESSAGES,
    _render_empty,
    _run_analysis,
    _show_rotating_spinner_while,
    render,
)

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
        "uploader_reset_token": 0,
        "overview_table_reset_token": 0,
        "last_zip_identity": None,
        "sample_fixtures_loaded": False,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _button_side_effect_for(clicked_label: str):
    """Build an ``st.button`` side effect that reports a click for exactly
    one label, mirroring real Streamlit semantics where only the button the
    user actually clicked returns ``True``. Avoids the "Clear all" button
    (rendered before the upload widgets in ``_render_empty``) being reported
    as clicked whenever a test only cares about a different button.
    """

    def _side_effect(label: str, **_kwargs) -> bool:
        return label == clicked_label

    return _side_effect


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
        patch("fortriage.views.overview.ai_insights.run_insights_generation"),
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
        patch("fortriage.views.overview.ai_insights.run_insights_generation"),
    ):
        mock_st.session_state = fake_state

        _run_analysis([])

    assert observed_during_call["in_progress"] is True
    assert fake_state.analysis_in_progress is False


# ── Rotating cosmetic spinner message (Group 5) ─────────────────────────────


def test_rotating_spinner_cycles_through_every_message() -> None:
    """`_show_rotating_spinner_while` shows each rotating message in order
    while the worker is alive, and stops once it finishes.

    Purely cosmetic: no real progress signal is read from the pipeline —
    `worker.is_alive()` is the only thing driving whether another message
    is shown.
    """
    fake_worker = MagicMock()
    # Alive for exactly len(_ROTATING_STATUS_MESSAGES) iterations, then done.
    alive_sequence = [True] * len(_ROTATING_STATUS_MESSAGES) + [False]
    fake_worker.is_alive.side_effect = alive_sequence

    with patch("fortriage.views.overview.st") as mock_st:
        _show_rotating_spinner_while(fake_worker)

    spinner_messages = [call.args[0] for call in mock_st.spinner.call_args_list]
    assert spinner_messages == list(_ROTATING_STATUS_MESSAGES)


def test_rotating_spinner_shows_nothing_when_worker_already_done() -> None:
    """If the worker has already finished, no spinner message is shown at all."""
    fake_worker = MagicMock()
    fake_worker.is_alive.return_value = False

    with patch("fortriage.views.overview.st") as mock_st:
        _show_rotating_spinner_while(fake_worker)

    mock_st.spinner.assert_not_called()


def test_rotating_spinner_wraps_around_for_long_running_analysis() -> None:
    """For a run longer than one full cycle, messages repeat from the start."""
    fake_worker = MagicMock()
    cycle_length = len(_ROTATING_STATUS_MESSAGES)
    # Alive for two full cycles, then done.
    alive_sequence = [True] * (cycle_length * 2) + [False]
    fake_worker.is_alive.side_effect = alive_sequence

    with patch("fortriage.views.overview.st") as mock_st:
        _show_rotating_spinner_while(fake_worker)

    spinner_messages = [call.args[0] for call in mock_st.spinner.call_args_list]
    assert spinner_messages == list(_ROTATING_STATUS_MESSAGES) * 2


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
        patch("fortriage.views.overview.run_pipeline") as mock_run_pipeline,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        # No button click at all here — "Clear all" must not fire either.
        mock_st.button.return_value = False

        _render_empty()

    run_analysis_calls = [
        call for call in mock_st.button.call_args_list if call.args[0] == "Run analysis"
    ]
    assert len(run_analysis_calls) == 1
    assert run_analysis_calls[0].kwargs.get("disabled") is True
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
        patch("fortriage.views.overview.run_pipeline") as mock_run_pipeline,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.return_value = False

        _render_empty()

    run_analysis_calls = [
        call for call in mock_st.button.call_args_list if call.args[0] == "Run analysis"
    ]
    assert len(run_analysis_calls) == 1
    assert run_analysis_calls[0].kwargs.get("disabled") is False
    mock_run_pipeline.assert_not_called()


# ── No-files-staged error message (bug fix #4) ──────────────────────────────


def test_render_empty_shows_no_files_error_and_skips_run_when_nothing_staged() -> None:
    """Clicking "Run analysis" with nothing staged shows a clear error and
    never invokes ``run_pipeline`` at all — instead of letting the pipeline
    run against an empty directory and surface Forti4D's raw
    ``FileNotFoundError`` technical message.

    Validates: Requirement 4 (error messaging quality, empty-corpus case).
    """
    fake_state = _fake_session_state(analysis_in_progress=False)

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
        patch("fortriage.views.overview.run_pipeline") as mock_run_pipeline,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.side_effect = _button_side_effect_for("Run analysis")

        _render_empty()

    mock_run_pipeline.assert_not_called()
    mock_st.error.assert_called_once()
    (message,), _ = mock_st.error.call_args
    assert "report_prioritization.csv" not in message
    assert "No file has been uploaded" in message


def test_render_empty_runs_analysis_when_files_are_staged() -> None:
    """Clicking "Run analysis" with staged files proceeds normally (no
    regression from the new empty-corpus guard).
    """
    fake_state = _fake_session_state(analysis_in_progress=False)
    staged = [StagedFile(name="main.f90", data=b"program main\nend\n")]

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
        patch(
            "fortriage.views.overview.run_pipeline", return_value=MagicMock()
        ) as mock_run_pipeline,
        patch("fortriage.views.overview.ai_insights.run_insights_generation"),
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = staged
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        # Only "Run analysis" reports a click; the chip for `main.f90` (a
        # direct-mechanism file, no "/") renders with no "×" at all now, and
        # "Clear all" is not clicked either.
        mock_st.button.side_effect = _button_side_effect_for("Run analysis")

        _render_empty()

    mock_run_pipeline.assert_called_once()
    mock_st.error.assert_not_called()


# ── Direct-mechanism chips have no "×" (UX plan) ────────────────────────────


def test_render_empty_direct_chip_has_no_remove_button() -> None:
    """A staged file with no "/" in its name (direct mechanism) renders
    without a "×" — removal for that mechanism is via the native uploader's
    own control instead.
    """
    fake_state = _fake_session_state(analysis_in_progress=False)
    staged = [StagedFile(name="main.f90", data=b"program main\nend\n")]

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
        patch("fortriage.views.overview.run_pipeline"),
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        chip_col, remove_col = MagicMock(), MagicMock()
        mock_st.columns.return_value = [chip_col, remove_col]
        mock_uploads.merge_upload_sources.return_value = staged
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.return_value = False

        _render_empty()

    remove_col.button.assert_not_called()
    remove_col.write.assert_called_with("")


def test_render_empty_zip_chip_has_remove_button() -> None:
    """A staged file with a "/" in its name (zip mechanism) still renders
    a removable "×", which adds it to `excluded_filenames`.
    """
    fake_state = _fake_session_state(analysis_in_progress=False)
    staged = [StagedFile(name="modulo_a/calc.f90", data=b"code")]

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
        patch("fortriage.views.overview.run_pipeline"),
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        chip_col, remove_col = MagicMock(), MagicMock()
        remove_col.button.return_value = True
        mock_st.columns.return_value = [chip_col, remove_col]
        mock_uploads.merge_upload_sources.return_value = staged
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.return_value = False

        _render_empty()

    assert "modulo_a/calc.f90" in fake_state.excluded_filenames
    mock_st.rerun.assert_called()


# ── "Clear all" button (UX plan) ─────────────────────────────────────────


def test_clear_all_button_resets_uploader_token_and_exclusions() -> None:
    """Clicking "Clear all" bumps the uploader reset token and clears
    `excluded_filenames`/`last_zip_identity`, then reruns.
    """
    fake_state = _fake_session_state(
        uploader_reset_token=2,
        excluded_filenames={"modulo_a/calc.f90"},
        last_zip_identity=("corpus.zip", 100),
    )

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.side_effect = _button_side_effect_for("🗑️ Clear all")

        _render_empty()

    assert fake_state.uploader_reset_token == 3
    assert fake_state.excluded_filenames == set()
    assert fake_state.last_zip_identity is None
    mock_st.rerun.assert_called_once()


def test_clear_all_button_not_clicked_leaves_state_untouched() -> None:
    """When "Clear all" is not clicked, no reset-related state changes."""
    fake_state = _fake_session_state(
        uploader_reset_token=2,
        excluded_filenames={"modulo_a/calc.f90"},
        last_zip_identity=("corpus.zip", 100),
    )

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        # No zip currently uploaded, and identity matches (None == None) —
        # `_sync_excluded_filenames_with_zip_identity` should not clear.
        mock_uploads.compute_zip_identity.return_value = ("corpus.zip", 100)
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.return_value = False

        _render_empty()

    assert fake_state.uploader_reset_token == 2
    assert fake_state.excluded_filenames == {"modulo_a/calc.f90"}
    assert fake_state.last_zip_identity == ("corpus.zip", 100)


# ── Zip identity change clears excluded_filenames ───────────────────────────


def test_zip_identity_change_clears_excluded_filenames() -> None:
    """When the uploaded zip's identity differs from the last-seen one,
    `excluded_filenames` is cleared (the zip was removed, replaced, or
    re-uploaded after removal).
    """
    fake_state = _fake_session_state(
        excluded_filenames={"stale/old.f90"},
        last_zip_identity=("old.zip", 100),
    )

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        # A different zip is now uploaded.
        mock_uploads.compute_zip_identity.return_value = ("new.zip", 200)
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.return_value = False

        _render_empty()

    assert fake_state.excluded_filenames == set()
    assert fake_state.last_zip_identity == ("new.zip", 200)


def test_zip_removed_clears_excluded_filenames() -> None:
    """When the zip disappears entirely (removed via its native control),
    `excluded_filenames` is cleared rather than persisting stale entries.
    """
    fake_state = _fake_session_state(
        excluded_filenames={"stale/old.f90"},
        last_zip_identity=("old.zip", 100),
    )

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.uploads") as mock_uploads,
    ):
        mock_st.session_state = fake_state
        mock_st.file_uploader.return_value = None
        mock_st.columns.return_value = [MagicMock(), MagicMock()]
        mock_uploads.merge_upload_sources.return_value = []
        mock_uploads.find_oversized_zip_entries.return_value = []
        mock_uploads.find_duplicate_direct_filenames.return_value = []
        mock_uploads.compute_zip_identity.return_value = None
        mock_uploads.compute_total_staged_size.return_value = 0
        mock_st.button.return_value = False

        _render_empty()

    assert fake_state.excluded_filenames == set()
    assert fake_state.last_zip_identity is None


# ── AI Insights: single invocation per successful run (ai-insights spec) ───


def test_run_analysis_success_triggers_ai_insights_generation_once() -> None:
    """A successful run invokes `ai_insights.run_insights_generation` exactly
    once, with the just-completed `PipelineResult`.

    Validates: Requirements 2.1, 2.2.
    """
    fake_state = _fake_session_state()
    fake_result = MagicMock(name="PipelineResult")
    staged_files = [StagedFile(name="main.f90", data=b"program main\nend\n")]

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch("fortriage.views.overview.run_pipeline", return_value=fake_result),
        patch(
            "fortriage.views.overview.ai_insights.run_insights_generation"
        ) as mock_run_insights_generation,
    ):
        mock_st.session_state = fake_state

        _run_analysis(staged_files)

    mock_run_insights_generation.assert_called_once_with(fake_result)


def test_overview_render_does_not_retrigger_ai_insights_on_rerun_with_result_set() -> (
    None
):
    """A subsequent rerun of `overview.render()`, with `pipeline_result`
    already set from a prior successful run, does not call
    `ai_insights.run_insights_generation` again — that call only ever
    happens inside `_run_analysis`, never from the results-state render
    path.

    Validates: Requirement 2.3.
    """
    fake_result = MagicMock(name="PipelineResult")
    fake_result.prioritization = MagicMock()
    fake_result.prioritization.__getitem__.return_value.nunique.return_value = 1
    fake_result.prioritization.__len__.return_value = 1

    fake_state = _fake_session_state(pipeline_result=fake_result, run_id="run_0001")

    with (
        patch("fortriage.views.overview.st") as mock_st,
        patch(
            "fortriage.views.overview.ai_insights.run_insights_generation"
        ) as mock_run_insights_generation,
        patch("fortriage.views.overview._render_results"),
    ):
        mock_st.session_state = fake_state

        render()

    mock_run_insights_generation.assert_not_called()
