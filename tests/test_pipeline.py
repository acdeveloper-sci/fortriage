"""Unit tests for :mod:`fortriage.pipeline`.

Covers the all-or-nothing loading behavior of ``run_pipeline`` for the three
report-explorer output files (``report_migration_strategy.csv``,
``common_coupling.csv``, ``report_clones.csv``) added on top of the original
prioritization/consolidated/summary outputs, plus a full successful run.

``subprocess.run`` is mocked so no real ``forti4d`` process is invoked; the
mock's side effect writes the requested subset of output files into the
``FORT_OUT`` directory that ``run_pipeline`` created, mimicking a successful
pipeline execution.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from fortriage.pipeline import PipelineResult, run_pipeline

# ── Minimal valid CSV/Markdown fixtures for each expected output file ───────

_OUTPUT_CONTENTS: dict[str, str] = {
    "report_prioritization.csv": (
        "File,Unit,Tier,Score\nmain.f90,MAIN,CRITICAL,95\nhelper.f90,HELPER,LOW,10\n"
    ),
    "report_consolidated.csv": (
        "File,Unit,CC,LOC\nmain.f90,MAIN,5,100\nhelper.f90,HELPER,2,20\n"
    ),
    "report_migration_strategy.csv": (
        "File,Unit,Strategy,Priority_Num\n"
        "main.f90,MAIN,REWRITE,1\n"
        "helper.f90,HELPER,KEEP,2\n"
    ),
    "common_coupling.csv": (
        "Common_Block,File,Unit\nBLK1,main.f90,MAIN\nBLK1,helper.f90,HELPER\n"
    ),
    "report_clones.csv": ("File,Unit,Clone_Of\nmain.f90,MAIN,\nhelper.f90,HELPER,\n"),
    "PROJECT_SUMMARY.md": "# Executive Summary\n\nSample project summary text.\n",
}


def _make_subprocess_run(files_to_write: dict[str, str]):
    """Build a fake ``subprocess.run`` that writes *files_to_write* to FORT_OUT.

    Mimics a successful ``forti4d`` invocation: returns a zero-return-code
    ``CompletedProcess`` and populates the given subset of expected output
    filenames (with fixture content) inside the temp directory passed via
    the ``FORT_OUT`` environment variable.
    """

    def _fake_run(*args, **kwargs):
        out_path = Path(kwargs["env"]["FORT_OUT"])
        for filename, content in files_to_write.items():
            (out_path / filename).write_text(content, encoding="utf-8")
        return subprocess.CompletedProcess(
            args=args[0] if args else [], returncode=0, stdout="", stderr=""
        )

    return _fake_run


@pytest.fixture
def source_dir(tmp_path: Path) -> Path:
    """A minimal source directory containing one trivial Fortran file."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.f90").write_text("program main\nend program main\n", encoding="utf-8")
    return src


@pytest.mark.parametrize(
    "missing_filename",
    ["report_migration_strategy.csv", "common_coupling.csv", "report_clones.csv"],
)
def test_run_pipeline_raises_filenotfound_for_missing_output(
    source_dir: Path, missing_filename: str
) -> None:
    """A missing required output raises FileNotFoundError naming that file."""
    files_to_write = {
        name: content
        for name, content in _OUTPUT_CONTENTS.items()
        if name != missing_filename
    }

    with patch(
        "fortriage.pipeline.subprocess.run",
        side_effect=_make_subprocess_run(files_to_write),
    ):
        with pytest.raises(FileNotFoundError) as exc_info:
            run_pipeline(source_dir)

    assert missing_filename in str(exc_info.value)


def test_run_pipeline_success_populates_all_six_fields(source_dir: Path) -> None:
    """A complete successful run returns a PipelineResult with all six fields."""
    with patch(
        "fortriage.pipeline.subprocess.run",
        side_effect=_make_subprocess_run(_OUTPUT_CONTENTS),
    ):
        result = run_pipeline(source_dir)

    assert isinstance(result, PipelineResult)

    dataframe_fields = (
        result.prioritization,
        result.consolidated,
        result.migration_strategy,
        result.common_coupling,
        result.clones,
    )
    for df in dataframe_fields:
        assert isinstance(df, pd.DataFrame)
        assert not df.empty

    assert isinstance(result.project_summary, str)
    assert result.project_summary.strip() != ""
