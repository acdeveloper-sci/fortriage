"""Unit tests for :mod:`fortriage.uploads`.

Covers the three upload mechanisms (direct files, zip archive, folder
picker) merged and validated by ``merge_upload_sources`` and
``extract_zip_entries``:

- Dedup precedence: direct beats zip beats folder.
- Exclusion removes a filename regardless of which mechanism staged it.
- Zip-slip mitigation: entries are staged using only their basename.
- Oversized zip entries are excluded.
- Non-allowlisted zip entry extensions are excluded without raising.

Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8
"""

from __future__ import annotations

import io
import zipfile
from unittest.mock import patch

from fortriage.uploads import StagedFile, extract_zip_entries, merge_upload_sources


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


def test_direct_beats_zip_and_folder_for_same_filename() -> None:
    """When a filename is staged by all three mechanisms, direct wins."""
    direct = [_MockUploadedFile("dup.f90", b"DIRECT")]
    zip_file = _make_zip({"dup.f90": b"ZIP"})
    folder = [StagedFile("dup.f90", b"FOLDER")]

    result = merge_upload_sources(direct, zip_file, folder, set())

    assert len(result) == 1
    assert result[0].name == "dup.f90"
    assert result[0].data == b"DIRECT"


def test_zip_beats_folder_when_no_direct_file() -> None:
    """When no direct file exists for the name, zip wins over folder."""
    zip_file = _make_zip({"dup.f90": b"ZIP"})
    folder = [StagedFile("dup.f90", b"FOLDER")]

    result = merge_upload_sources([], zip_file, folder, set())

    assert len(result) == 1
    assert result[0].name == "dup.f90"
    assert result[0].data == b"ZIP"


def test_folder_used_when_only_source_for_name() -> None:
    """A filename staged only by the folder mechanism is retained as-is."""
    folder = [StagedFile("solo.f90", b"FOLDER")]

    result = merge_upload_sources([], None, folder, set())

    assert len(result) == 1
    assert result[0].name == "solo.f90"
    assert result[0].data == b"FOLDER"


# ── Exclusion regardless of source (Requirement 3.8) ────────────────────────


def test_exclusion_removes_direct_file() -> None:
    """A filename in excluded_filenames is absent even when staged directly."""
    direct = [_MockUploadedFile("skip.f90", b"DIRECT")]

    result = merge_upload_sources(direct, None, [], {"skip.f90"})

    assert result == []


def test_exclusion_removes_zip_entry() -> None:
    """A filename in excluded_filenames is absent even when staged via zip."""
    zip_file = _make_zip({"skip.f90": b"ZIP"})

    result = merge_upload_sources([], zip_file, [], {"skip.f90"})

    assert result == []


def test_exclusion_removes_folder_file() -> None:
    """A filename in excluded_filenames is absent even when staged via folder."""
    folder = [StagedFile("skip.f90", b"FOLDER")]

    result = merge_upload_sources([], None, folder, {"skip.f90"})

    assert result == []


def test_exclusion_only_removes_named_filename() -> None:
    """Exclusion is scoped to the named filename; other entries survive."""
    direct = [_MockUploadedFile("skip.f90", b"A"), _MockUploadedFile("keep.f90", b"B")]

    result = merge_upload_sources(direct, None, [], {"skip.f90"})

    assert len(result) == 1
    assert result[0].name == "keep.f90"


# ── Zip-slip mitigation (Requirement 3.5) ───────────────────────────────────


def test_zip_slip_relative_traversal_flattened_to_basename() -> None:
    """A zip entry with a `../` path is staged using only its basename."""
    zip_file = _make_zip({"../../etc/evil.f90": b"EVIL"})

    result = extract_zip_entries(zip_file)

    assert len(result) == 1
    assert result[0].name == "evil.f90"
    assert result[0].data == b"EVIL"


def test_zip_slip_absolute_path_flattened_to_basename() -> None:
    """A zip entry with an absolute path is staged using only its basename."""
    zip_file = _make_zip({"/absolute/path/evil.f90": b"EVIL"})

    result = extract_zip_entries(zip_file)

    assert len(result) == 1
    assert result[0].name == "evil.f90"
    assert result[0].data == b"EVIL"


# ── Oversized entries excluded (Requirement 3.6) ────────────────────────────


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


# ── Non-allowlisted extensions excluded (Requirement 3.7) ───────────────────


def test_non_allowlisted_extension_excluded_without_raising() -> None:
    """A zip entry with a disallowed extension is silently excluded."""
    zip_file = _make_zip(
        {"readme.txt": b"not fortran", "malware.exe": b"binary", "ok.f90": b"program"}
    )

    result = extract_zip_entries(zip_file)

    names = {sf.name for sf in result}
    assert names == {"ok.f90"}
