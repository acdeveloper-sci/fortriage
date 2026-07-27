"""Prompt_Loader — loads externally-authored LLM prompt text at runtime.

All prompt content used by the AI Insights feature (domain framing,
grounding excerpts, format rules, few-shot examples, chat guardrail) lives
as Markdown files under ``config.PROMPTS_DIR``, never hardcoded as string
literals in Python. This module is the sole reader of that directory.
"""

from __future__ import annotations

from fortriage import config


class PromptNotFoundError(Exception):
    """Raised when `name` does not resolve to a real file under
    `config.PROMPTS_DIR`."""


def load_prompt(name: str) -> str:
    """Read and return the text content of the prompt file *name*.

    Parameters
    ----------
    name:
        Filename (relative to `config.PROMPTS_DIR`) of the prompt resource
        to load, e.g. ``"system_domain_framing.md"``.

    Returns
    -------
    str
        The file's full UTF-8 text content.

    Raises
    ------
    PromptNotFoundError
        If the resolved path does not exist.
    """
    path = config.PROMPTS_DIR / name
    if not path.exists():
        raise PromptNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8")
