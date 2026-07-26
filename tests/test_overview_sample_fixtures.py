"""Unit tests for the "Load sample fixtures" one-click button (Group 4).

Covers ``_resolve_effective_zip_source``, the helper that decides whether
``merge_upload_sources`` receives a real uploaded zip or a fallback wrapping
the committed ``SAMPLE_FIXTURES_ZIP`` — reusing the existing zip upload path
(``extract_zip_entries`` / ``merge_upload_sources``) rather than introducing
a new loading mechanism, and the "Load sample fixtures" button wiring in
``_render_empty``.
"""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fortriage.config import SAMPLE_FIXTURES_ZIP
from fortriage.views.overview import _render_empty, _resolve_effective_zip_source

# ── Helpers ───────────────────────────────────────────────────────────────


def _fake_session_state(**overrides) -> SimpleNamespace:
    """Build a lightweight attribute-access fake for ``st.session_state``."""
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


# ── _resolve_effective_zip_source ───────────────────────────────────────────


def test_real_upload_takes_precedence_over_sample_fixtures() -> None:
    """A real uploaded zip is returned unchanged, even if the sample-fixtures
    flag is set (a real upload always wins).
    """
    fake_zip = MagicMock(name="UploadedZip")

    with patch("fortriage.views.overview.st") as mock_st:
        mock_st.session_state = _fake_session_state(sample_fixtures_loaded=True)

        result = _resolve_effective_zip_source(fake_zip)

    assert result is fake_zip


def test_no_zip_and_flag_unset_resolves_to_none() -> None:
    """With no real upload and the flag never set, resolves to `None`."""
    with patch("fortriage.views.overview.st") as mock_st:
        mock_st.session_state = _fake_session_state(sample_fixtures_loaded=False)

        result = _resolve_effective_zip_source(None)

    assert result is None


def test_no_zip_and_flag_set_falls_back_to_sample_fixtures_bytes() -> None:
    """With no real upload and the flag set, falls back to a file-like
    object wrapping the committed `SAMPLE_FIXTURES_ZIP`'s real bytes.
    """
    with patch("fortriage.views.overview.st") as mock_st:
        mock_st.session_state = _fake_session_state(sample_fixtures_loaded=True)

        result = _resolve_effective_zip_source(None)

    assert isinstance(result, io.BytesIO)
    assert result.getvalue() == SAMPLE_FIXTURES_ZIP.read_bytes()


# ── "Load sample fixtures" button wiring in _render_empty ──────────────────


def test_clicking_load_sample_fixtures_sets_flag_and_reruns() -> None:
    """Clicking "Load sample fixtures" sets the flag and triggers a rerun."""
    fake_state = _fake_session_state()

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

        def _button_side_effect(label: str, **_kwargs) -> bool:
            return label == "📦 Load sample fixtures"

        mock_st.button.side_effect = _button_side_effect

        _render_empty()

    assert fake_state.sample_fixtures_loaded is True
    mock_st.rerun.assert_called_once()


def test_not_clicking_load_sample_fixtures_leaves_flag_untouched() -> None:
    """Without a click, the sample-fixtures flag stays at its prior value."""
    fake_state = _fake_session_state(sample_fixtures_loaded=False)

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

    assert fake_state.sample_fixtures_loaded is False
    mock_st.rerun.assert_not_called()


def test_clear_all_resets_sample_fixtures_flag() -> None:
    """Clicking "Clear all" also clears the sample-fixtures flag, so a
    fresh render falls back to `None` (no zip) rather than reloading the
    sample corpus silently.
    """
    fake_state = _fake_session_state(sample_fixtures_loaded=True)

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

        def _button_side_effect(label: str, **_kwargs) -> bool:
            return label == "🗑️ Clear all"

        mock_st.button.side_effect = _button_side_effect

        _render_empty()

    assert fake_state.sample_fixtures_loaded is False
