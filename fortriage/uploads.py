"""Multi-mechanism upload merging and validation for ForTriage.

This module normalizes source files staged through three upload
mechanisms — direct multi-file selection, a ``.zip`` archive, and a
folder picker — into a single, deduplicated, validated list of
:class:`StagedFile` instances ready to be written into the pipeline's
source directory.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

from fortriage.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_MB


@dataclass(frozen=True)
class StagedFile:
    """A single in-memory staged upload.

    Duck-type compatible with Streamlit's ``UploadedFile`` (``.name`` and
    ``.getbuffer()``), so all three upload mechanisms can be treated
    uniformly downstream.
    """

    name: str
    data: bytes

    def getbuffer(self) -> bytes:
        """Return the file's raw bytes, mirroring ``UploadedFile.getbuffer()``."""
        return self.data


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
        :data:`MAX_FILE_SIZE_MB`. Every entry's path is flattened to its
        basename (zip-slip mitigation) before staging. Directory entries,
        non-allowlisted extensions, and oversized entries are silently
        excluded.
    """
    max_size_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    staged: list[StagedFile] = []

    with zipfile.ZipFile(zip_file) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue

            basename = Path(info.filename).name
            if not basename:
                continue

            extension = Path(basename).suffix.lower()
            if extension not in ALLOWED_EXTENSIONS:
                continue

            if info.file_size > max_size_bytes:
                continue

            data = archive.read(info)
            staged.append(StagedFile(name=basename, data=data))

    return staged


def merge_upload_sources(
    direct_files: list,
    zip_file,
    folder_files: list[StagedFile],
    excluded_filenames: set[str],
) -> list[StagedFile]:
    """Merge direct, zip, and folder upload sources into one staged list.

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
    folder_files:
        Files already staged by the folder picker component (or ``None``),
        pre-validated against ``ALLOWED_EXTENSIONS`` and
        ``MAX_FILE_SIZE_MB`` by that component.
    excluded_filenames:
        Filenames to omit from the result regardless of which mechanism
        staged them (populated by removing a staged-file chip).

    Preconditions
    -------------
    - ``direct_files`` is whatever ``st.file_uploader(accept_multiple_files=True)``
      returns (``list[UploadedFile]`` or ``None``).
    - ``folder_files`` already passed through the folder picker's own
      extension/size validation (defense in depth; this function does not
      re-validate).

    Postconditions
    ---------------
    - No two entries in the returned list share a ``name`` (first-registered
      mechanism wins: direct files, then zip, then folder).
    - Every ``name`` in ``excluded_filenames`` is absent from the result,
      regardless of which mechanism it came from.
    - Order of mechanisms checked (direct -> zip -> folder) is the *only*
      tie-break rule; nothing else determines which duplicate survives.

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

    for sf in folder_files or []:
        if sf.name not in staged:
            staged[sf.name] = sf

    return [sf for name, sf in staged.items() if name not in excluded_filenames]
