"""Interface for invoking the Forti4D pipeline via subprocess.

This module encapsulates all interaction with the external ``forti4d`` tool.
The rest of the application depends only on the :func:`run_pipeline` signature
and the :class:`PipelineResult` dataclass — making the backing implementation
swappable (e.g., replace subprocess with an AWS Lambda call) without touching
downstream code.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from fortriage.config import (
    COMMON_COUPLING,
    FORTI4D_COMMAND,
    FORTI4D_FLAGS,
    PROJECT_SUMMARY,
    REPORT_CLONES,
    REPORT_CONSOLIDATED,
    REPORT_MIGRATION_STRATEGY,
    REPORT_PRIORITIZATION,
    STDERR_TAIL_LINES,
)


class PipelineError(Exception):
    """Raised when the Forti4D pipeline exits with a non-zero return code.

    Also raised for unexpected system-level failures while invoking it
    (e.g. the ``forti4d`` executable is not found in PATH), wrapping the
    original exception so callers only ever need to handle one exception
    type for "the pipeline could not produce a result".
    """


@dataclass(frozen=True)
class PipelineResult:
    """In-memory representation of key pipeline outputs.

    All data is loaded before temporary directories are cleaned up,
    so no file-path references escape this object.
    """

    prioritization: pd.DataFrame
    """Prioritized findings grouped by tier (CRITICAL/HIGH/MEDIUM/LOW/DEAD_CODE)."""

    consolidated: pd.DataFrame
    """Full consolidated report with ~34 diagnostic columns."""

    migration_strategy: pd.DataFrame
    """Per-unit migration strategy report, sorted by Priority_Num."""

    common_coupling: pd.DataFrame
    """Common-block coupling report."""

    clones: pd.DataFrame
    """Duplicate/near-duplicate unit detection report."""

    project_summary: str
    """Executive summary in Markdown format."""


def run_pipeline(source_dir: Path) -> PipelineResult:
    """Run the Forti4D pipeline on *source_dir* and return parsed results.

    Parameters
    ----------
    source_dir:
        Path to a directory containing Fortran source files to analyze.

    Returns
    -------
    PipelineResult
        Parsed CSV data and Markdown summary loaded into memory.

    Raises
    ------
    PipelineError
        If the ``forti4d`` process exits with a non-zero return code, or
        if invoking it fails at the system level (e.g. the executable is
        not found in PATH).
    FileNotFoundError
        If expected output files are missing after a successful run.
    """
    with (
        tempfile.TemporaryDirectory(prefix="fortriage_src_") as tmp_src,
        tempfile.TemporaryDirectory(prefix="fortriage_out_") as tmp_out,
    ):
        src_path = Path(tmp_src)
        out_path = Path(tmp_out)

        # Copy user-provided sources into an isolated temp directory.
        shutil.copytree(source_dir, src_path, dirs_exist_ok=True)

        # Build environment with FORT_SRC and FORT_OUT for the pipeline.
        # PYTHONIOENCODING forces UTF-8 stdout/stderr in the child process,
        # avoiding UnicodeEncodeError on Windows (cp1252 can't handle ✓/✗).
        env = {
            **os.environ,
            "FORT_SRC": str(src_path),
            "FORT_OUT": str(out_path),
            "PYTHONIOENCODING": "utf-8",
        }

        try:
            result = subprocess.run(  # noqa: S603
                [FORTI4D_COMMAND, *FORTI4D_FLAGS],
                env=env,
                capture_output=True,
                text=True,
            )
        except Exception as exc:
            # Safety net for unexpected system-level failures invoking the
            # subprocess itself (e.g. the `forti4d` executable is not on
            # PATH, raising FileNotFoundError from subprocess.run) — these
            # are distinct from a completed-but-failing forti4d run
            # (handled by the `returncode != 0` branch below) and would
            # otherwise surface to the user as a raw Streamlit traceback.
            raise PipelineError(
                f"Could not start the forti4d analysis process: {exc}"
            ) from exc

        if result.returncode != 0:
            raise PipelineError(
                f"forti4d exited with code {result.returncode}.\n"
                f"stderr: {_tail(result.stderr, STDERR_TAIL_LINES)}"
            )

        # Read outputs into memory BEFORE the temp dirs are deleted.
        prioritization = _read_csv(out_path / REPORT_PRIORITIZATION)
        consolidated = _read_csv(out_path / REPORT_CONSOLIDATED)
        migration_strategy = _read_csv(out_path / REPORT_MIGRATION_STRATEGY)
        common_coupling = _read_csv(out_path / COMMON_COUPLING)
        clones = _read_csv(out_path / REPORT_CLONES)
        summary = _read_text(out_path / PROJECT_SUMMARY)

    return PipelineResult(
        prioritization=prioritization,
        consolidated=consolidated,
        migration_strategy=migration_strategy,
        common_coupling=common_coupling,
        clones=clones,
        project_summary=summary,
    )


# ── Private helpers ──────────────────────────────────────────────────────────


def _tail(text: str, max_lines: int) -> str:
    """Return the last *max_lines* non-empty lines of *text*, stripped.

    Used to curate a `PipelineError` message: forti4d's raw stderr can be
    long and mostly irrelevant to the actual failure, so only the trailing
    lines (which tend to carry the actual error) are kept.

    :param text: Raw stderr text (already whitespace-stripped by the
        caller is not required — leading/trailing blank lines are ignored
        here).
    :param max_lines: Maximum number of trailing lines to keep.
    :return: The trailing lines joined back with newlines, or the literal
        string ``"(no output)"`` if *text* has no non-empty lines at all.
    """
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return "(no output)"
    return "\n".join(lines[-max_lines:])


def _read_csv(path: Path) -> pd.DataFrame:
    """Read a CSV file or raise :exc:`FileNotFoundError` with a clear message."""
    if not path.exists():
        raise FileNotFoundError(f"Expected pipeline output not found: {path.name}")
    return pd.read_csv(path)


def _read_text(path: Path) -> str:
    """Read a text file or raise :exc:`FileNotFoundError` with a clear message."""
    if not path.exists():
        raise FileNotFoundError(f"Expected pipeline output not found: {path.name}")
    return path.read_text(encoding="utf-8")
