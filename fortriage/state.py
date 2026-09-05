"""Session state lifecycle management for ForTriage.

This module is the single source of truth for every ``st.session_state`` key
used by the dashboard: their documented defaults, initialization, and reset.
No other module should set a session_state default inline — all defaults are
defined here so `init_session_state` and `reset_session_state` stay
authoritative and in sync.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import streamlit as st

if TYPE_CHECKING:
    from fortriage.pipeline import PipelineResult


def _defaults() -> dict[str, Any]:
    """Build a fresh dict of default values for every session_state key.

    Returns a new dict (and fresh mutable containers for
    ``overview_filters`` and ``excluded_filenames``) on every call so that
    repeated `init`/`reset` invocations never alias the same `dict`/`set`
    instance across calls.
    """
    pipeline_result: PipelineResult | None = None
    return {
        "pipeline_result": pipeline_result,
        "analysis_in_progress": False,
        "current_view": "overview",
        "selected_unit": None,
        "overview_filters": {"search": "", "type": "ALL", "tier": "ALL"},
        "excluded_filenames": set(),
        "report_explorer_tab": "migration_strategy",
        "last_run_completed_at": None,
        "run_id": None,
        "modal_unit": None,
        "overview_table_reset_token": 0,
        "uploader_reset_token": 0,
        "last_zip_identity": None,
        # `True` after the "Load sample fixtures" button is clicked, so the
        # committed `SAMPLE_FIXTURES_ZIP` is fed through the existing zip
        # upload path (see `views/overview.py`) until reset.
        "sample_fixtures_loaded": False,
        # AI Insights (ai-insights spec): exactly one of
        # `ai_insights_result`/`ai_insights_error` is non-`None` once
        # `run_insights_generation` has returned for the current run —
        # never both, never neither.
        "ai_insights_result": None,
        "ai_insights_kpis": None,
        "ai_insights_error": None,
        "llm_provider_label": None,
        "llm_model_name": None,
        "chat_context": None,
        "chat_history": [],
    }


def init_session_state() -> None:
    """Set every documented key to its default IF NOT already present.

    Idempotent — safe to call on every rerun. Keys already present in
    ``st.session_state`` are left untouched.
    """
    for key, value in _defaults().items():
        if key not in st.session_state:
            st.session_state[key] = value


def reset_session_state() -> None:
    """Reset every documented key to its default in one call.

    Used by the "New Analysis" action. Unlike `init_session_state`, this
    unconditionally overwrites every key, regardless of its current value.
    """
    for key, value in _defaults().items():
        st.session_state[key] = value
