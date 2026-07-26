"""Unit tests for :mod:`fortriage.uploads`.

Covers the two upload mechanisms (direct files, zip archive) merged and
validated by ``merge_upload_sources`` and ``extract_zip_entries``. A third
mechanism (a custom folder-picker component) was evaluated and dropped
from scope — see ``uploads.py``'s module docstring — so it has no coverage
here.

- Dedup precedence: direct beats zip.
- Exclusion removes a filename regardless of which mechanism staged it.
- Zip-slip mitigation: entries are staged with subfolder structure
  preserved, validated by path containment against a virtual root
  (rather than flattened to a basename).
- Same-basename files in different subfolders both survive (they are
  distinct files Forti4D analyzes separately).
- Oversized zip entries are excluded, and reported via
  ``find_oversized_zip_entries`` for the aggregate user-facing warning.
- Non-allowlisted zip entry extensions are excluded without raising.

Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8
"""

from __future__ import annotations

import io
import zipfile
from unittest.mock import patch

from fortriage.uploads import (
    StagedFile,
    compute_total_staged_size,
    compute_zip_identity,
    extract_zip_entries,
    find_duplicate_direct_filenames,
    find_oversized_zip_entries,
    merge_upload_sources,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


class _MockUploadedFile:
    """Duck-type stand-in for Streamlit's ``UploadedFile``.

    Exposes ``.name`` and ``.getbuffer()`` like the real thing, without
    needing to import or construct streamlit's actual class.
    """

    def __init__(self, name: str, data: bytes) -> None:
        self.name = name
        self._data = data

    def getbuffer(self) -> bytes:
        return self._data


def _make_zip(entries: dict[str, bytes]) -> io.BytesIO:
    """Build an in-memory zip archive from a ``{filename: data}`` mapping."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for filename, data in entries.items():
            archive.writestr(filename, data)
    buf.seek(0)
    return buf


# ── Dedup precedence (Requirement 3.4) ──────────────────────────────────────


def test_direct_beats_zip_for_same_filename() -> None:
    """When a filename is staged by both mechanisms, direct wins."""
    direct = [_MockUploadedFile("dup.f90", b"DIRECT")]
    zip_file = _make_zip({"dup.f90": b"ZIP"})

    result = merge_upload_sources(direct, zip_file, set())

    assert len(result) == 1
    assert result[0].name == "dup.f90"
    assert result[0].data == b"DIRECT"


def test_zip_used_when_no_direct_file() -> None:
    """When no direct file exists for the name, the zip entry is retained."""
    zip_file = _make_zip({"solo.f90": b"ZIP"})

    result = merge_upload_sources([], zip_file, set())

    assert len(result) == 1
    assert result[0].name == "solo.f90"
    assert result[0].data == b"ZIP"


# ── Exclusion regardless of source (Requirement 3.8) ────────────────────────


def test_exclusion_removes_direct_file() -> None:
    """A filename in excluded_filenames is absent even when staged directly."""
    direct = [_MockUploadedFile("skip.f90", b"DIRECT")]

    result = merge_upload_sources(direct, None, {"skip.f90"})

    assert result == []


def test_exclusion_removes_zip_entry() -> None:
    """A filename in excluded_filenames is absent even when staged via zip."""
    zip_file = _make_zip({"skip.f90": b"ZIP"})

    result = merge_upload_sources([], zip_file, {"skip.f90"})

    assert result == []


def test_exclusion_only_removes_named_filename() -> None:
    """Exclusion is scoped to the named filename; other entries survive."""
    direct = [_MockUploadedFile("skip.f90", b"A"), _MockUploadedFile("keep.f90", b"B")]

    result = merge_upload_sources(direct, None, {"skip.f90"})

    assert len(result) == 1
    assert result[0].name == "keep.f90"


# ── Zip-slip mitigation via path containment (Requirement 3.5) ─────────────
#
# The mitigation no longer flattens every entry to its basename. Instead,
# each candidate path is resolved against a fixed virtual root and rejected
# if it would resolve outside of it. Subfolder structure is preserved for
# legitimate relative paths.


def test_zip_slip_relative_traversal_is_rejected() -> None:
    """A zip entry with a `../` traversal path is rejected entirely.

    Resolving `../../etc/evil.f90` against the virtual root escapes it, so
    the entry must not be staged under any name — not even its basename.
    """
    zip_file = _make_zip({"../../etc/evil.f90": b"EVIL"})

    result = extract_zip_entries(zip_file)

    assert result == []


def test_zip_slip_absolute_path_is_rejected() -> None:
    """A zip entry with an absolute path is rejected entirely."""
    zip_file = _make_zip({"/absolute/path/evil.f90": b"EVIL"})

    result = extract_zip_entries(zip_file)

    assert result == []


def test_legitimate_relative_subfolder_path_is_preserved() -> None:
    """A well-formed relative path within the archive keeps its subfolder."""
    zip_file = _make_zip({"modulo_a/calc.f90": b"CODE"})

    result = extract_zip_entries(zip_file)

    assert len(result) == 1
    assert result[0].name == "modulo_a/calc.f90"
    assert result[0].data == b"CODE"


def test_deeply_nested_relative_path_is_preserved() -> None:
    """Multiple levels of legitimate nesting are preserved as-is."""
    zip_file = _make_zip({"src/legacy/utils/calc.f90": b"CODE"})

    result = extract_zip_entries(zip_file)

    assert len(result) == 1
    assert result[0].name == "src/legacy/utils/calc.f90"


# ── Same-basename files in different subfolders both survive ───────────────
#
# This is the scenario that basename-flattening used to silently collapse:
# two distinct source files that Forti4D analyzes separately, which merely
# happen to share a filename because they live in different directories.


def test_same_basename_in_different_folders_both_survive_extraction() -> None:
    """extract_zip_entries keeps both same-basename files from different folders."""
    zip_file = _make_zip(
        {
            "modulo_a/calc.f90": b"CONTENT_A",
            "modulo_b/calc.f90": b"CONTENT_B",
        }
    )

    result = extract_zip_entries(zip_file)

    assert len(result) == 2
    names = {sf.name for sf in result}
    assert names == {"modulo_a/calc.f90", "modulo_b/calc.f90"}
    contents = {sf.name: sf.data for sf in result}
    assert contents["modulo_a/calc.f90"] == b"CONTENT_A"
    assert contents["modulo_b/calc.f90"] == b"CONTENT_B"


def test_same_basename_in_different_folders_both_survive_merge() -> None:
    """merge_upload_sources no longer collides same-basename files from
    different folders, since their full relative paths are now distinct
    dedup keys.
    """
    zip_file = _make_zip(
        {
            "modulo_a/calc.f90": b"CONTENT_A",
            "modulo_b/calc.f90": b"CONTENT_B",
        }
    )

    result = merge_upload_sources([], zip_file, set())

    assert len(result) == 2
    contents = {sf.name: sf.data for sf in result}
    assert contents["modulo_a/calc.f90"] == b"CONTENT_A"
    assert contents["modulo_b/calc.f90"] == b"CONTENT_B"


# ── Oversized entries excluded and reported (Requirement 3.6) ──────────────


def test_oversized_zip_entry_excluded_without_raising() -> None:
    """An entry exceeding MAX_FILE_SIZE_MB is excluded, no exception raised."""
    zip_file = _make_zip({"small.f90": b"ok", "big.f90": b"x" * 100})

    with patch("fortriage.uploads.MAX_FILE_SIZE_MB", 0):
        # 0 MB cap in bytes = 0; any non-empty entry exceeds it.
        result = extract_zip_entries(zip_file)

    names = {sf.name for sf in result}
    assert "big.f90" not in names
    assert "small.f90" not in names  # also exceeds a 0-byte cap


def test_within_size_limit_entry_included() -> None:
    """An entry within MAX_FILE_SIZE_MB is included."""
    zip_file = _make_zip({"small.f90": b"ok"})

    with patch("fortriage.uploads.MAX_FILE_SIZE_MB", 1):
        result = extract_zip_entries(zip_file)

    assert len(result) == 1
    assert result[0].name == "small.f90"


def test_find_oversized_zip_entries_reports_skipped_names() -> None:
    """find_oversized_zip_entries names every entry excluded for size,
    mirroring extract_zip_entries's own exclusion decision, so a caller can
    build a single aggregate warning (Requirement 3.6).
    """
    zip_file = _make_zip(
        {"small.f90": b"ok", "big.f90": b"x" * 100, "also_big.f90": b"y" * 100}
    )

    with patch("fortriage.uploads.MAX_FILE_SIZE_MB", 0):
        oversized = find_oversized_zip_entries(zip_file)

    # With a 0-byte cap, every non-empty entry is "oversized" — including
    # "small.f90", consistent with extract_zip_entries's own behavior under
    # the same patched limit.
    assert set(oversized) == {"small.f90", "big.f90", "also_big.f90"}


def test_find_oversized_zip_entries_reports_nothing_within_limit() -> None:
    """No entries are reported when every entry is within the size limit."""
    zip_file = _make_zip({"small.f90": b"ok"})

    with patch("fortriage.uploads.MAX_FILE_SIZE_MB", 1):
        oversized = find_oversized_zip_entries(zip_file)

    assert oversized == []


def test_find_oversized_zip_entries_returns_empty_list_for_none() -> None:
    """A `None` zip_file (no zip uploaded) reports no oversized entries."""
    assert find_oversized_zip_entries(None) == []


def test_find_oversized_zip_entries_preserves_subfolder_names() -> None:
    """Reported oversized entry names preserve their subfolder structure,
    consistent with extract_zip_entries's own naming.
    """
    zip_file = _make_zip({"modulo_a/big.f90": b"x" * 100})

    with patch("fortriage.uploads.MAX_FILE_SIZE_MB", 0):
        oversized = find_oversized_zip_entries(zip_file)

    assert oversized == ["modulo_a/big.f90"]


# ── Non-allowlisted extensions excluded (Requirement 3.7) ───────────────────


def test_non_allowlisted_extension_excluded_without_raising() -> None:
    """A zip entry with a disallowed extension is silently excluded."""
    zip_file = _make_zip(
        {"readme.txt": b"not fortran", "malware.exe": b"binary", "ok.f90": b"program"}
    )

    result = extract_zip_entries(zip_file)

    names = {sf.name for sf in result}
    assert names == {"ok.f90"}


# ── Direct-mechanism basename collision (bug fix #8) ────────────────────────
#
# Direct multi-file selections carry no source path (webkitRelativePath is
# only populated by a webkitdirectory picker, per MDN — not by a normal
# multi-file selection), so a second direct file sharing a name with an
# already-selected one cannot be distinguished or preserved. It must be
# rejected explicitly (not silently dropped, and not compared against zip
# entries, which are keyed by full relative path and cannot collide this way).


def test_find_duplicate_direct_filenames_detects_repeat_within_direct_only() -> None:
    """A second direct file repeating an earlier direct file's name is flagged."""
    direct = [
        _MockUploadedFile("calc.f90", b"FIRST"),
        _MockUploadedFile("calc.f90", b"SECOND"),
    ]

    rejected = find_duplicate_direct_filenames(direct)

    assert rejected == ["calc.f90"]


def test_find_duplicate_direct_filenames_ignores_distinct_names() -> None:
    """Distinct direct filenames are never flagged."""
    direct = [
        _MockUploadedFile("a.f90", b"A"),
        _MockUploadedFile("b.f90", b"B"),
    ]

    assert find_duplicate_direct_filenames(direct) == []


def test_find_duplicate_direct_filenames_returns_empty_for_none() -> None:
    """`None` direct_files (nothing selected) reports no duplicates."""
    assert find_duplicate_direct_filenames(None) == []


def test_merge_upload_sources_keeps_earliest_direct_file_on_name_collision() -> None:
    """The earliest-selected direct file wins; the later one is dropped from
    the merged result (structurally, via the existing dict-based dedup) —
    `find_duplicate_direct_filenames` is what names it for a UI warning.
    """
    direct = [
        _MockUploadedFile("calc.f90", b"FIRST"),
        _MockUploadedFile("calc.f90", b"SECOND"),
    ]

    result = merge_upload_sources(direct, None, set())

    assert len(result) == 1
    assert result[0].data == b"FIRST"


# ── Zip identity signature (UX plan: excluded_filenames dedicated to zip) ──


class _MockZipFile:
    """Duck-type stand-in exposing `.name`/`.size`, matching `UploadedFile`."""

    def __init__(self, name: str, size: int) -> None:
        self.name = name
        self.size = size


def test_compute_zip_identity_returns_none_for_no_zip() -> None:
    """`compute_zip_identity(None)` returns `None` (no zip uploaded)."""
    assert compute_zip_identity(None) is None


def test_compute_zip_identity_returns_name_and_size_tuple() -> None:
    """A present zip's identity is its `(name, size)` pair."""
    zip_file = _MockZipFile("corpus.zip", 4096)

    assert compute_zip_identity(zip_file) == ("corpus.zip", 4096)


def test_compute_zip_identity_differs_for_different_zips() -> None:
    """Two zips with different names or sizes produce different identities."""
    a = compute_zip_identity(_MockZipFile("corpus.zip", 4096))
    b = compute_zip_identity(_MockZipFile("other.zip", 4096))
    c = compute_zip_identity(_MockZipFile("corpus.zip", 8192))

    assert a != b
    assert a != c


def test_compute_zip_identity_matches_for_same_zip() -> None:
    """The same zip (same name and size) produces the same identity twice."""
    first = compute_zip_identity(_MockZipFile("corpus.zip", 4096))
    second = compute_zip_identity(_MockZipFile("corpus.zip", 4096))

    assert first == second


# ── Total staged size (large-corpus warning input) ─────────────────────────


def test_compute_total_staged_size_sums_every_file() -> None:
    """The total is the sum of every staged file's byte length."""
    staged = [
        StagedFile(name="a.f90", data=b"12345"),
        StagedFile(name="b.f90", data=b"1234567890"),
    ]

    assert compute_total_staged_size(staged) == 15


def test_compute_total_staged_size_returns_zero_for_empty_list() -> None:
    """An empty staged-file list has a total size of zero."""
    assert compute_total_staged_size([]) == 0
