"""Multi-mechanism upload merging and validation for ForTriage.

This module normalizes source files staged through two upload
mechanisms — direct multi-file selection and a ``.zip`` archive — into a
single, deduplicated, validated list of :class:`StagedFile` instances
ready to be written into the pipeline's source directory. A third
mechanism (a custom folder-picker component) was evaluated and dropped
from scope: ``st.components.v1.html`` has no return-value bridge back to
Python (that requires ``st.components.v1.declare_component`` with a
compiled frontend build), so it could never actually receive selected
files. The ``.zip`` mechanism already covers the same "upload a whole
folder" use case without that limitation.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from fortriage.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_MB


@dataclass(frozen=True)
class StagedFile:
    """A single in-memory staged upload.

    Duck-type compatible with Streamlit's ``UploadedFile`` (``.name`` and
    ``.getbuffer()``), so both upload mechanisms can be treated uniformly
    downstream.
    """

    name: str
    data: bytes

    def getbuffer(self) -> bytes:
        """Return the file's raw bytes, mirroring ``UploadedFile.getbuffer()``."""
        return self.data


_VIRTUAL_BASE: Path = Path("/__fortriage_zip_root__").resolve()
"""Fixed virtual root used only for path-containment validation.

Never touches the real filesystem — ``extract_zip_entries`` never writes to
disk. Every candidate entry path is resolved against this virtual root and
must remain a descendant of it, which is what actually stops zip-slip
traversal (``../../etc/evil.f90``) or absolute-path entries from escaping,
rather than relying on stripping to a basename.
"""


def extract_zip_entries(zip_file) -> list[StagedFile]:
    """Extract valid entries from an uploaded ``.zip`` archive.

    Parameters
    ----------
    zip_file:
        A zip-like file object (e.g. Streamlit's ``UploadedFile``) that
        can be passed directly to :class:`zipfile.ZipFile`.

    Returns
    -------
    list[StagedFile]
        One entry per zip member whose extension is in
        :data:`ALLOWED_EXTENSIONS` and whose size does not exceed
        :data:`MAX_FILE_SIZE_MB`. Every entry's relative subfolder
        structure is preserved (e.g. ``modulo_a/calc.f90``) — this matters
        because Forti4D distinguishes files by their real path internally,
        even though report columns only show the basename. Zip-slip is
        mitigated by resolving each candidate path against a fixed virtual
        root and rejecting any entry that would resolve outside of it
        (path traversal via ``../``, or an absolute path), rather than by
        flattening to a basename. Directory entries, non-allowlisted
        extensions, and oversized entries are silently excluded.
    """
    max_size_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    staged: list[StagedFile] = []

    with zipfile.ZipFile(zip_file) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue

            relative_name = _resolve_contained_relative_path(info.filename)
            if relative_name is None:
                continue

            extension = Path(relative_name).suffix.lower()
            if extension not in ALLOWED_EXTENSIONS:
                continue

            if info.file_size > max_size_bytes:
                continue

            data = archive.read(info)
            staged.append(StagedFile(name=relative_name, data=data))

    return staged


def _resolve_contained_relative_path(zip_entry_name: str) -> str | None:
    """Validate a zip entry's path stays within the virtual root, if resolved.

    Replaces basename-flattening as the zip-slip mitigation: entries are
    kept as relative paths (preserving subfolder structure) as long as
    resolving them against :data:`_VIRTUAL_BASE` never escapes it.

    :param zip_entry_name: The raw ``filename`` from a
        :class:`zipfile.ZipInfo` entry, as stored in the archive.
    :return: The entry's path relative to the virtual root, using ``/``
        separators (e.g. ``"modulo_a/calc.f90"``), or ``None`` if the
        entry is empty, absolute, or would resolve outside the virtual
        root (a zip-slip traversal attempt).
    """
    raw_path = PurePosixPath(zip_entry_name)
    if not zip_entry_name or raw_path.is_absolute():
        return None

    candidate = (_VIRTUAL_BASE / raw_path).resolve()
    if not candidate.is_relative_to(_VIRTUAL_BASE):
        return None

    relative_name = candidate.relative_to(_VIRTUAL_BASE).as_posix()
    return relative_name or None


def find_oversized_zip_entries(zip_file) -> list[str]:
    """Return the relative names of zip entries excluded for exceeding size.

    Mirrors :func:`extract_zip_entries`'s path resolution and allowlist
    checks, but reports the names of entries that would be EXCLUDED for
    exceeding :data:`MAX_FILE_SIZE_MB`, rather than the ones that survive.
    Used to build a single aggregate user-facing warning listing skipped
    filenames (Requirement 3.6). Safe to call on the same ``zip_file``
    object already passed to :func:`extract_zip_entries` / read via
    :class:`zipfile.ZipFile`, since ``ZipFile`` seeks to absolute offsets
    internally rather than relying on the stream's current position.

    Parameters
    ----------
    zip_file:
        A zip-like file object, or ``None`` (returns an empty list).

    Returns
    -------
    list[str]
        Relative names (with subfolder structure preserved) of every
        allowlisted-extension entry that exceeds :data:`MAX_FILE_SIZE_MB`.
    """
    if zip_file is None:
        return []

    max_size_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    oversized: list[str] = []

    with zipfile.ZipFile(zip_file) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue

            relative_name = _resolve_contained_relative_path(info.filename)
            if relative_name is None:
                continue

            extension = Path(relative_name).suffix.lower()
            if extension not in ALLOWED_EXTENSIONS:
                continue

            if info.file_size > max_size_bytes:
                oversized.append(relative_name)

    return oversized


def compute_zip_identity(zip_file) -> tuple[str, int] | None:
    """Return a lightweight identity signature for the current zip upload.

    Used to detect when the uploaded zip has changed (removed, replaced,
    or re-uploaded after removal) so that ``excluded_filenames`` — now
    dedicated solely to zip-sourced chips, since direct-mechanism chips no
    longer expose a removal control here — can be cleared when it no
    longer refers to entries from the *current* zip.

    :param zip_file: The currently uploaded zip file object (exposes
        ``.name`` and ``.size``, matching Streamlit's ``UploadedFile``), or
        ``None`` if no zip is uploaded.
    :return: A ``(name, size)`` tuple identifying the zip, or ``None`` when
        ``zip_file`` is ``None``. Not a cryptographic identity — a practical
        signature sufficient to detect "the user picked a different file",
        consistent with this module's existing pragmatic validation style.
    """
    if zip_file is None:
        return None
    return (zip_file.name, zip_file.size)


def compute_total_staged_size(staged_files: list[StagedFile]) -> int:
    """Return the combined byte size of every staged file.

    :param staged_files: The merged, deduplicated list of staged files
        (e.g. the return value of :func:`merge_upload_sources`).
    :return: Sum of ``len(sf.data)`` across *staged_files*; ``0`` for an
        empty list.
    """
    return sum(len(sf.data) for sf in staged_files)


def find_duplicate_direct_filenames(direct_files: list) -> list[str]:
    """Return names rejected for repeating within the direct-upload mechanism.

    Unlike zip entries, files selected through the direct multi-file
    uploader carry no source path (``webkitRelativePath`` is only
    populated by a ``webkitdirectory`` picker, not by a normal multi-file
    selection — there is no folder-selection mechanism in this app to
    populate it either way). So two direct files sharing a basename cannot
    be told apart by path the way zip entries can; the earliest-selected
    one is kept and every later one with the same name is rejected.
    :func:`merge_upload_sources` already implements the "first wins"
    behavior structurally (a dict keyed by name), but does so silently —
    this function names which direct-mechanism files were rejected so a
    caller can surface an explicit warning instead.

    Parameters
    ----------
    direct_files:
        Whatever ``st.file_uploader(accept_multiple_files=True)`` returns
        (``list[UploadedFile]`` or ``None``).

    Returns
    -------
    list[str]
        Names of direct files rejected because an earlier direct file
        already claimed that same name. Does not consider zip entries —
        those are keyed by their full relative path and cannot collide
        with a direct file's plain basename in a way that would cause a
        silent loss.
    """
    seen: set[str] = set()
    rejected: list[str] = []
    for uf in direct_files or []:
        if uf.name in seen:
            rejected.append(uf.name)
        else:
            seen.add(uf.name)
    return rejected


def merge_upload_sources(
    direct_files: list,
    zip_file,
    excluded_filenames: set[str],
) -> list[StagedFile]:
    """Merge direct and zip upload sources into one staged list.

    Parameters
    ----------
    direct_files:
        Whatever ``st.file_uploader(accept_multiple_files=True)`` returns
        (``list[UploadedFile]`` or ``None``). Each item has ``.name`` and
        ``.getbuffer()``.
    zip_file:
        A zip-like ``UploadedFile``, or ``None`` if no zip was uploaded.
        When not ``None``, its entries are extracted via
        :func:`extract_zip_entries`.
    excluded_filenames:
        Filenames to omit from the result regardless of which mechanism
        staged them (populated by removing a staged-file chip).

    Preconditions
    -------------
    - ``direct_files`` is whatever ``st.file_uploader(accept_multiple_files=True)``
      returns (``list[UploadedFile]`` or ``None``).

    Postconditions
    ---------------
    - No two entries in the returned list share a ``name`` (first-registered
      mechanism wins: direct files, then zip; within direct files, the
      earliest-selected file wins over a later one with the same name —
      see :func:`find_duplicate_direct_filenames` to detect and warn about
      this specific case, since direct files carry no path to distinguish
      them by).
    - Every ``name`` in ``excluded_filenames`` is absent from the result,
      regardless of which mechanism it came from.
    - Order of mechanisms checked (direct -> zip) is the *only* tie-break
      rule; nothing else determines which duplicate survives.

    Loop invariants
    ----------------
    At the start of each loop iteration, ``staged`` contains no duplicate
    keys (trivially true since it's a ``dict``) and every value already
    inserted came from a strictly earlier-checked mechanism than the one
    currently being iterated.

    Returns
    -------
    list[StagedFile]
        The deduplicated, exclusion-filtered merged staged files.
    """
    staged: dict[str, StagedFile] = {}

    for uf in direct_files or []:
        if uf.name not in staged:
            staged[uf.name] = StagedFile(uf.name, uf.getbuffer())

    if zip_file is not None:
        for sf in extract_zip_entries(zip_file):
            if sf.name not in staged:
                staged[sf.name] = sf

    return [sf for name, sf in staged.items() if name not in excluded_filenames]
