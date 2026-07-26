"""Unit tests for the Overview empty-state upload warnings.

Covers two previously-missing user-facing warnings:

- Requirement 3.6: a single aggregate warning listing zip entries skipped
  for exceeding ``MAX_FILE_SIZE_MB`` (confirmed to have never actually been
  wired up before this change — ``extract_zip_entries`` excluded oversized
  entries silently, with no user-facing signal at all).
- A warning for same-basename files staged from different subfolders (now
  that subfolder structure is preserved rather than flattened, both files
  survive, but the ``File`` column in Forti4D's reports may not
  distinguish them from each other).
"""

from __future__ import annotations

from unittest.mock import patch

from fortriage.config import LARGE_CORPUS_WARNING_THRESHOLD_MB
from fortriage.uploads import StagedFile
from fortriage.views.overview import (
    _render_duplicate_basename_warning,
    _render_large_corpus_warning,
    _render_oversized_entries_warning,
    _render_rejected_direct_duplicates_warning,
)

# ── Oversized-entries warning (Requirement 3.6) ─────────────────────────────


def test_oversized_warning_shown_when_entries_are_skipped() -> None:
    """A warning is shown naming every entry skipped for exceeding the limit."""
    with (
        patch(
            "fortriage.views.overview.uploads.find_oversized_zip_entries",
            return_value=["big.f90", "modulo_a/also_big.f90"],
        ),
        patch("fortriage.views.overview.st") as mock_st,
    ):
        _render_oversized_entries_warning(zip_file="fake_zip")

    mock_st.warning.assert_called_once()
    (message,), _ = mock_st.warning.call_args
    assert "big.f90" in message
    assert "modulo_a/also_big.f90" in message


def test_oversized_warning_not_shown_when_nothing_skipped() -> None:
    """No warning is rendered when no entries were skipped for size."""
    with (
        patch(
            "fortriage.views.overview.uploads.find_oversized_zip_entries",
            return_value=[],
        ),
        patch("fortriage.views.overview.st") as mock_st,
    ):
        _render_oversized_entries_warning(zip_file="fake_zip")

    mock_st.warning.assert_not_called()


def test_oversized_warning_not_shown_when_no_zip_uploaded() -> None:
    """No warning is rendered when no zip file was uploaded at all."""
    with (
        patch(
            "fortriage.views.overview.uploads.find_oversized_zip_entries",
            return_value=[],
        ) as mock_find,
        patch("fortriage.views.overview.st") as mock_st,
    ):
        _render_oversized_entries_warning(zip_file=None)

    mock_find.assert_called_once_with(None)
    mock_st.warning.assert_not_called()


# ── Duplicate-basename warning ──────────────────────────────────────────────


def test_duplicate_basename_warning_shown_for_same_name_different_folders() -> None:
    """A warning is shown when two staged files share a basename across folders."""
    staged_files = [
        StagedFile(name="modulo_a/calc.f90", data=b"A"),
        StagedFile(name="modulo_b/calc.f90", data=b"B"),
    ]

    with patch("fortriage.views.overview.st") as mock_st:
        _render_duplicate_basename_warning(staged_files)

    mock_st.warning.assert_called_once()
    (message,), _ = mock_st.warning.call_args
    assert "calc.f90" in message


def test_duplicate_basename_warning_not_shown_for_distinct_basenames() -> None:
    """No warning is rendered when every staged file has a distinct basename."""
    staged_files = [
        StagedFile(name="modulo_a/calc.f90", data=b"A"),
        StagedFile(name="modulo_b/other.f90", data=b"B"),
    ]

    with patch("fortriage.views.overview.st") as mock_st:
        _render_duplicate_basename_warning(staged_files)

    mock_st.warning.assert_not_called()


def test_duplicate_basename_warning_not_shown_for_empty_list() -> None:
    """No warning is rendered when there are no staged files at all."""
    with patch("fortriage.views.overview.st") as mock_st:
        _render_duplicate_basename_warning([])

    mock_st.warning.assert_not_called()


def test_duplicate_basename_warning_ignores_single_occurrence() -> None:
    """A basename appearing only once (no subfolder collision) triggers no warning."""
    staged_files = [StagedFile(name="calc.f90", data=b"A")]

    with patch("fortriage.views.overview.st") as mock_st:
        _render_duplicate_basename_warning(staged_files)

    mock_st.warning.assert_not_called()


# ── Rejected direct-mechanism duplicate warning (bug fix #8) ────────────────


def test_rejected_direct_duplicates_warning_shown_when_names_rejected() -> None:
    """A warning names every direct-mechanism file rejected for repeating a name."""
    with (
        patch(
            "fortriage.views.overview.uploads.find_duplicate_direct_filenames",
            return_value=["calc.f90"],
        ),
        patch("fortriage.views.overview.st") as mock_st,
    ):
        _render_rejected_direct_duplicates_warning(direct_files=["fake"])

    mock_st.warning.assert_called_once()
    (message,), _ = mock_st.warning.call_args
    assert "calc.f90" in message


def test_rejected_direct_duplicates_warning_not_shown_when_none_rejected() -> None:
    """No warning is rendered when no direct-mechanism name collision occurred."""
    with (
        patch(
            "fortriage.views.overview.uploads.find_duplicate_direct_filenames",
            return_value=[],
        ),
        patch("fortriage.views.overview.st") as mock_st,
    ):
        _render_rejected_direct_duplicates_warning(direct_files=["fake"])

    mock_st.warning.assert_not_called()


# ── Large-corpus warning (Group 2) ──────────────────────────────────────────


def test_large_corpus_warning_shown_when_over_threshold() -> None:
    """A generic warning is shown when the staged corpus exceeds the threshold."""
    over_threshold_bytes = LARGE_CORPUS_WARNING_THRESHOLD_MB * 1024 * 1024 + 1
    staged_files = [StagedFile(name="big.f90", data=b"x" * over_threshold_bytes)]

    with patch("fortriage.views.overview.st") as mock_st:
        _render_large_corpus_warning(staged_files)

    mock_st.warning.assert_called_once()
    (message,), _ = mock_st.warning.call_args
    # Message is generic on purpose: no specific MB figure or dataset name.
    assert "Large corpus detected" in message
    assert str(LARGE_CORPUS_WARNING_THRESHOLD_MB) not in message


def test_large_corpus_warning_not_shown_at_or_under_threshold() -> None:
    """No warning is rendered when the staged corpus is at or under the threshold."""
    at_threshold_bytes = LARGE_CORPUS_WARNING_THRESHOLD_MB * 1024 * 1024
    staged_files = [StagedFile(name="ok.f90", data=b"x" * at_threshold_bytes)]

    with patch("fortriage.views.overview.st") as mock_st:
        _render_large_corpus_warning(staged_files)

    mock_st.warning.assert_not_called()


def test_large_corpus_warning_not_shown_for_empty_list() -> None:
    """No warning is rendered when no files are staged at all."""
    with patch("fortriage.views.overview.st") as mock_st:
        _render_large_corpus_warning([])

    mock_st.warning.assert_not_called()
