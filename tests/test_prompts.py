"""Unit tests for :mod:`fortriage.prompts`.

Covers ``load_prompt``'s two core behaviors: reading an existing prompt
file's full text content, and raising ``PromptNotFoundError`` (naming the
missing path) when the requested file does not exist.

``config.PROMPTS_DIR`` is patched directly to a `tmp_path` fixture for each
test, rather than setting the `FORTRIAGE_PROMPTS_DIR` env var — the module
constant is computed once at import time from that env var, so setting it
after import would have no effect on the already-resolved value.

Validates: Requirements 10.3
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from fortriage.prompts import PromptNotFoundError, load_prompt


# ── load_prompt: existing file ──────────────────────────────────────────────


def test_load_prompt_returns_file_content_for_existing_file(tmp_path: Path) -> None:
    """load_prompt returns the exact text content of an existing file."""
    (tmp_path / "system_domain_framing.md").write_text(
        "You are a Fortran triage assistant.\n", encoding="utf-8"
    )

    with patch("fortriage.prompts.config.PROMPTS_DIR", tmp_path):
        result = load_prompt("system_domain_framing.md")

    assert result == "You are a Fortran triage assistant.\n"


def test_load_prompt_reads_multiline_utf8_content_without_mangling(
    tmp_path: Path,
) -> None:
    """load_prompt correctly reads multi-line, UTF-8 (non-ASCII) content."""
    content = "Línea uno\nLínea dos — em dash test\nÚltima línea: ✓\n"
    (tmp_path / "few_shot_example.md").write_text(content, encoding="utf-8")

    with patch("fortriage.prompts.config.PROMPTS_DIR", tmp_path):
        result = load_prompt("few_shot_example.md")

    assert result == content


# ── load_prompt: missing file ───────────────────────────────────────────────


def test_load_prompt_raises_promptnotfounderror_for_missing_file(
    tmp_path: Path,
) -> None:
    """load_prompt raises PromptNotFoundError for a filename that does not
    exist in PROMPTS_DIR, naming the file/path that was not found."""
    with patch("fortriage.prompts.config.PROMPTS_DIR", tmp_path):
        with pytest.raises(PromptNotFoundError) as exc_info:
            load_prompt("does_not_exist.md")

    message = str(exc_info.value)
    assert "does_not_exist.md" in message
