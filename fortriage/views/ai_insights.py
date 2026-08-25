"""AI Insights view: LLM-generated executive summary + hidden follow-up chat.

This module owns the AI Insights tab: it orchestrates generation
(``run_insights_generation``, triggered once per successful analysis run
from ``views/overview.py``) and renders the 5 KPI cards + 3 free-text
sections (Overview, Key Risks, Recommended Actions). The chat sub-feature
is fully implemented but stays behind ``config.AI_INSIGHTS_CHAT_ENABLED``
(``False`` for this spec) — its entry point never renders while that flag
is off.

Never imports ``google``/``google.genai`` directly — all provider access
goes through :mod:`fortriage.gemini_client`.
"""

from __future__ import annotations

import streamlit as st

from fortriage import config, gemini_client, insights_context
from fortriage.gemini_client import LLMConfig
from fortriage.pipeline import PipelineResult

_GENERIC_ERROR_MESSAGE: str = (
    "AI Insights could not be generated for this run. Please try again."
)
"""Shown on any failure path (rate limit, timeout, malformed response) —
never mentions the provider name or leaks technical details."""


def run_insights_generation(result: PipelineResult) -> None:
    """Generate AI Insights for *result* and store it in `session_state`.

    Called either once by `views/overview.py::_run_analysis()` right after
    a successful run, or by this module's own "Retry" button. Never
    raises — every failure from `insights_context`/`gemini_client` is
    caught here so a broken AI Insights step can never fail the pipeline
    run that just succeeded.

    :param result: The just-completed run's `PipelineResult`.
    """
    st.session_state.ai_insights_error = None
    context = insights_context.build_insights_context(result)
    llm_config = _load_llm_config()
    try:
        raw_json = gemini_client.generate_insights(context, llm_config)
        sections = insights_context.parse_insights_response(raw_json)
    except (gemini_client.LLMError, insights_context.InsightsParseError):
        st.session_state.ai_insights_result = None
        st.session_state.ai_insights_kpis = None
        st.session_state.ai_insights_error = _GENERIC_ERROR_MESSAGE
        return
    st.session_state.ai_insights_result = sections
    st.session_state.ai_insights_kpis = context["kpis"]
    st.session_state.chat_context = insights_context.build_chat_context(
        result, sections
    )


def render() -> None:
    """Dispatch to the empty-state fallback, error state, or results state."""
    if st.session_state.pipeline_result is None:
        st.info("Run an analysis from the Overview tab to see AI Insights.")
        return

    st.title("AI Insights")
    st.caption("AI-generated executive summary of this run's results.")

    if st.session_state.ai_insights_error:
        st.error(st.session_state.ai_insights_error)
        if st.button("Retry", key="ai_insights_retry"):
            run_insights_generation(st.session_state.pipeline_result)
            st.rerun()
        return

    if st.session_state.ai_insights_result is None:
        st.info("AI Insights has not been generated yet.")
        return

    # CSS for the insights panel: adaptive height with internal scroll
    st.html("""
        <style>
        div.stVerticalBlock.st-key-insights_panel {
            height: calc(100vh - 640px) !important;
            max-height: calc(100vh - 640px) !important;
            min-height: 150px !important;
            border: 1px solid #3A3F4B !important;
            overflow-y: scroll !important;
            overflow-x: hidden !important;
            padding: 15px 20px 15px 15px  !important;
        }
        </style>
        """)

    with st.container(key="insights_panel"):
        _render_kpi_row(st.session_state.ai_insights_kpis)
        st.caption(
            "AI-generated content — verify against the underlying reports "
            "before making migration decisions."
        )
        _render_sections(st.session_state.ai_insights_result)

    if config.AI_INSIGHTS_CHAT_ENABLED:
        _render_chat()


# ── Private helpers ──────────────────────────────────────────────────────────


def _load_llm_config() -> LLMConfig:
    """Build the provider config from `st.secrets`.

    The API key is never hardcoded — it is read from `st.secrets` here,
    the only place in this module that touches Streamlit's secrets
    mechanism. Managed by the deployer via Streamlit Community Cloud's
    Settings -> Secrets panel, never committed to the repo.

    `st.secrets.get(key, default)` only covers a missing *key* — if no
    `secrets.toml` file exists at all (e.g. running locally without one
    configured), Streamlit raises `StreamlitSecretNotFoundError` instead
    of returning the default. That failure is caught here and treated the
    same as an unconfigured key (an empty API key), which then surfaces
    as a normal auth failure from the SDK inside `generate_insights`,
    normalized to `LLMError` — this function itself must never raise, so
    a missing secrets file can never break the analysis run that already
    succeeded.
    """
    try:
        api_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        api_key = ""
    return LLMConfig(
        api_key=api_key,
        model=config.AI_INSIGHTS_MODEL,
        timeout_seconds=config.AI_INSIGHTS_TIMEOUT_SECONDS,
    )


def _render_kpi_row(kpis: dict) -> None:
    """Render the 5 KPI cards in a single row.

    :param kpis: The `kpis` dict from `insights_context.build_insights_context`
        (`units_analyzed`, `legacy_pct_avg`, `dead_code_units`,
        `critical_risk_units`, `direct_migration_candidates`).
    """
    cols = st.columns(5)
    cols[0].metric("Units analyzed", kpis["units_analyzed"])
    cols[1].metric("Legacy code (avg)", f"{kpis['legacy_pct_avg']:.1f}%")
    cols[2].metric("Dead code units", kpis["dead_code_units"])
    cols[3].metric("Critical risk units", kpis["critical_risk_units"])
    cols[4].metric("Direct migration candidates", kpis["direct_migration_candidates"])


def _render_sections(sections: insights_context.InsightsSections) -> None:
    """Render the Overview, Key Risks, and Recommended Actions sections.

    :param sections: The parsed `InsightsSections` for the current run.
    """
    st.subheader("Overview")
    st.write(" ".join(sections.overview))

    st.subheader("Key Risks")
    for risk in sections.key_risks:
        st.markdown(f"- {risk}")

    st.subheader("Recommended Actions")
    for index, action in enumerate(sections.recommended_actions, start=1):
        st.markdown(f"{index}. {action}")


def _render_chat() -> None:
    """Render the follow-up chat UI, using only native Streamlit chat widgets.

    Only reachable while `config.AI_INSIGHTS_CHAT_ENABLED` is `True` — the
    caller in `render()` gates this entirely behind that single flag.

    Uses a fixed-height native container for the message history (with
    internal scroll managed by Streamlit) and ``st.chat_input`` placed
    outside so it stays pinned at the bottom of the viewport.
    """
    st.subheader("Ask a follow-up question")
    st.caption(
        "Forti can make mistakes — verify important findings against the "
        "underlying data. Messages here are processed via Google's free-tier "
        "Gemini API, which may use submitted content to improve its products."
    )

    chat_container = st.container(height=200, border=True)

    with chat_container:
        for turn in st.session_state.chat_history:
            avatar = "🩺" if turn["role"] == "model" else "🧑‍💻"
            st.chat_message(turn["role"], avatar=avatar).write(turn["text"])

    user_message = st.chat_input("Ask about this run's results...")
    if not user_message:
        return

    st.session_state.chat_history.append({"role": "user", "text": user_message})
    chat_container.chat_message("user", avatar="🧑‍💻").write(user_message)

    llm_config = _load_llm_config()
    try:
        reply = gemini_client.send_chat_message(
            st.session_state.chat_context,
            st.session_state.chat_history[:-1],
            user_message,
            llm_config,
        )
    except gemini_client.LLMError:
        reply = _GENERIC_ERROR_MESSAGE

    st.session_state.chat_history.append({"role": "model", "text": reply})
    chat_container.chat_message("model", avatar="🩺").write(reply)
