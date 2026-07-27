"""Static check: prompt content is never hardcoded as a literal in `.py` files.

Property 11: Prompts nunca hardcodeados
    Validates: Requirements 10.1, 10.4

This is a finite-domain check (a known set of prompt files vs. a known set
of source files), not a generative property — it scans every `.py` file
under `fortriage/` (source code only) for literal, verbatim lines copied
from any of the `prompts/*.md` resource files, and asserts none are found.
`prompts.py`'s own file-reading logic (`load_prompt`) is exempt, since it
legitimately reads — but never embeds — that content.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_FORTRIAGE_ROOT = _REPO_ROOT / "fortriage"
_PROMPTS_DIR = _REPO_ROOT / "prompts"

_MIN_SIGNATURE_LENGTH = 40
"""Minimum line length (in characters) to treat as a meaningful, unlikely-
to-collide-by-coincidence "signature" line worth checking for verbatim
copies. Short lines (e.g. markdown headers, blank lines) are skipped, since
matching those in unrelated Python code would be a false positive, not
evidence of hardcoding."""


def _extract_signature_lines(prompt_path: Path) -> list[str]:
    """Return every non-trivial, sufficiently long line from *prompt_path*,
    stripped of leading/trailing whitespace and markdown list/heading
    markers, to use as a verbatim-copy signature."""
    signatures = []
    for raw_line in prompt_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip().lstrip("-* ").lstrip("#").strip()
        if len(line) >= _MIN_SIGNATURE_LENGTH:
            signatures.append(line)
    return signatures


def _python_source_files() -> list[Path]:
    """Every `.py` file under `fortriage/`, excluding `prompts.py` itself
    (whose sole job is to read — never embed — this content)."""
    return [path for path in _FORTRIAGE_ROOT.rglob("*.py") if path.name != "prompts.py"]


@pytest.mark.parametrize(
    "prompt_filename",
    [
        "system_domain_framing.md",
        "grounding_excerpt.md",
        "format_rules.md",
        "few_shot_example.md",
        "chat_guardrail.md",
    ],
)
def test_prompt_content_is_not_hardcoded_in_source(prompt_filename: str) -> None:
    """No `.py` file under `fortriage/` (other than `prompts.py`'s own
    file-reading logic) contains a verbatim line copied from this prompt
    file.

    Property 11: Prompts nunca hardcodeados.
    Validates: Requirements 10.1, 10.4.
    """
    prompt_path = _PROMPTS_DIR / prompt_filename
    assert prompt_path.exists(), f"Expected prompt file not found: {prompt_path}"

    signatures = _extract_signature_lines(prompt_path)
    assert signatures, (
        f"{prompt_filename} produced no signature lines to check against — "
        "this test would pass vacuously; lower _MIN_SIGNATURE_LENGTH or "
        "verify the file has real content."
    )

    offenders: list[str] = []
    for source_path in _python_source_files():
        source_text = source_path.read_text(encoding="utf-8")
        for signature in signatures:
            if signature in source_text:
                offenders.append(
                    f"{source_path.relative_to(_REPO_ROOT)} contains a line "
                    f"verbatim from {prompt_filename}: {signature[:60]!r}"
                )

    assert offenders == [], "\n".join(offenders)
