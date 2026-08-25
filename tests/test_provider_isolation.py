"""Static import-isolation check: only `gemini_client.py` may import `google`.

Property 6: Aislamiento del proveedor
    Validates: Requirements 8.2, 8.3, 11.1, 11.4

Statically inspects the AST of the listed source modules and asserts none
of them import `google` or `google.genai`, in any code path — this is
checked via static analysis (no imports are actually executed), so it
catches the prohibition even if a module is never invoked in a given test
run.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_FORTRIAGE_ROOT = Path(__file__).resolve().parent.parent / "fortriage"

_MODULES_THAT_MUST_NOT_IMPORT_GOOGLE = [
    "insights_context.py",
    "state.py",
    "config.py",
    "views/ai_insights.py",
]
"""Every module the design explicitly prohibits from importing the Google
SDK — `gemini_client.py` (and only it) is the sole authorized adapter."""


def _module_imports_google(path: Path) -> bool:
    """Return whether *path*'s AST contains any `import google`/
    `from google...` statement, at any nesting level (including inside
    functions/classes, not just top-level)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name.split(".")[0] == "google" for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module is not None and node.module.split(".")[0] == "google":
                return True
    return False


@pytest.mark.parametrize("relative_path", _MODULES_THAT_MUST_NOT_IMPORT_GOOGLE)
def test_module_does_not_import_google_sdk(relative_path: str) -> None:
    """None of the listed modules import `google`/`google.genai`, anywhere
    in their source — not just at the top-level import block.

    Property 6: Aislamiento del proveedor.
    Validates: Requirements 8.2, 8.3, 11.1, 11.4.
    """
    module_path = _FORTRIAGE_ROOT / relative_path
    if not module_path.exists():
        # views/ai_insights.py is implemented in a later task (6.x); the
        # property is vacuously satisfied until the module exists, and is
        # re-checked automatically by this same test once it does.
        pytest.skip(f"{relative_path} does not exist yet (implemented later)")

    assert not _module_imports_google(module_path), (
        f"{relative_path} must never import the Google SDK — only "
        "gemini_client.py is authorized to."
    )


def test_gemini_client_is_the_only_module_importing_google() -> None:
    """Across the entire `fortriage/` package, only the authorized adapter
    modules import `google`/`google.genai`: `gemini_client.py` (legacy,
    pending removal) and `llm/gemini_native.py` (new adapter).

    Property 6: Aislamiento del proveedor.
    Validates: Requirements 8.2, 8.3, 11.1, 11.4.
    """
    _AUTHORIZED_GOOGLE_IMPORTERS = {"gemini_client.py", "gemini_native.py"}

    offenders = [
        str(path.relative_to(_FORTRIAGE_ROOT))
        for path in _FORTRIAGE_ROOT.rglob("*.py")
        if path.name not in _AUTHORIZED_GOOGLE_IMPORTERS
        and _module_imports_google(path)
    ]

    assert offenders == [], (
        f"Found Google SDK imports outside authorized adapters: {offenders}"
    )
