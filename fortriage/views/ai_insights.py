"""AI Insights view: LLM-generated executive summary + follow-up chat.

This module owns the AI Insights tab: it orchestrates generation
(``run_insights_generation``, triggered once per successful analysis run
from ``views/overview.py``) and renders the 5 KPI cards + 3 free-text
sections (Overview, Key Risks, Recommended Actions). The chat sub-feature
is fully implemented but stays behind ``config.AI_INSIGHTS_CHAT_ENABLED``
— its entry point never renders while that flag is off.

Never imports provider SDKs directly — all provider access goes through
the ``fortriage.llm`` abstraction layer.
"""

from __future__ import annotations

import logging

import streamlit as st
from pydantic import ValidationError

from fortriage import config, insights_context
from fortriage.llm import (
    InsightsResponse,
    LLMConfigError,
    LLMError,
    build_llm_config,
    get_provider,
    load_llm_profile,
)
from fortriage.pipeline import PipelineResult

_GENERIC_ERROR_MESSAGE: str = (
    "AI Insights could not be generated for this run. Please try again."
)
"""Shown on any failure path — never mentions the provider name or leaks
technical details."""

_logger = logging.getLogger(__name__)


def _user_facing_error(exc: Exception) -> str:
    """Produce a user-facing error message from a caught LLM exception.

    Inspects the exception and its cause to classify the failure into a
    small set of actionable messages. Never leaks provider names, API keys,
    or raw HTTP error text.
    """
    cause = exc.__cause__

    # HTTP status-code classification (both requests.HTTPError and genai SDK
    # errors carry the status code — inspect the string representation as a
    # last resort since the SDK wraps errors differently).
    status_code: int | None = None
    if hasattr(cause, "response") and hasattr(cause.response, "status_code"):
        status_code = cause.response.status_code
    elif cause is not None:
        # genai SDK: status code appears in the exception message as "503 …"
        msg = str(cause)
        for code in (429, 503, 503, 401, 400, 404):
            if str(code) in msg:
                status_code = code
                break

    if status_code == 429:
        return (
            "The AI provider is rate-limiting requests right now. "
            "Wait a moment and try again."
        )
    if status_code == 503:
        return (
            "The AI provider is temporarily unavailable (high demand). "
            "Try again in a minute."
        )
    if status_code == 401:
        return (
            "AI Insights could not authenticate with the provider. "
            "Check the API key in your secrets configuration."
        )
    if status_code in (400, 404):
        return (
            "The AI provider rejected the request (unsupported model or "
            "configuration). Check the active profile in llm_config.toml."
        )

    # Timeout / connection
    if "timed out" in str(exc).lower() or "timeout" in str(exc).lower():
        return (
            "The AI provider did not respond in time. "
            "Check your connection and try again."
        )
    if "connection" in str(exc).lower():
        return (
            "Could not reach the AI provider. "
            "Check your network connection and try again."
        )

    # Pydantic validation: model responded but output was malformed
    from pydantic import ValidationError as _VE

    if isinstance(exc, _VE) or "validation" in type(exc).__name__.lower():
        return (
            "The AI model returned a response that could not be parsed. "
            "Try again — the model may produce a valid response on retry."
        )

    return _GENERIC_ERROR_MESSAGE


def run_insights_generation(result: PipelineResult) -> None:
    """Generate AI Insights for *result* and store it in `session_state`.

    Called either once by `views/overview.py::_run_analysis()` right after
    a successful run, or by this module's own "Retry" button. Never
    raises — every failure from the LLM layer or validation is caught here
    so a broken AI Insights step can never fail the pipeline run that
    already succeeded.

    :param result: The just-completed run's `PipelineResult`.
    """
    st.session_state.ai_insights_error = None
    context = insights_context.build_insights_context(result)

    try:
        llm_config, adapter_name, provider_label = _load_llm_config()
        provider = get_provider(llm_config, adapter_name)
        raw_json = provider.generate_insights(context, llm_config)
        sections = InsightsResponse.model_validate_json(raw_json)
    except (LLMError, LLMConfigError, ValidationError) as exc:
        _logger.warning(
            "AI Insights generation failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        st.session_state.ai_insights_result = None
        st.session_state.ai_insights_kpis = None
        st.session_state.ai_insights_error = _user_facing_error(exc)
        st.session_state.llm_provider_label = None
        st.session_state.llm_model_name = None
        return
    st.session_state.ai_insights_result = sections
    st.session_state.ai_insights_kpis = context["kpis"]
    st.session_state.llm_provider_label = provider_label
    st.session_state.llm_model_name = llm_config.model
    st.session_state.chat_context = insights_context.build_chat_context(
        result, sections
    )


def render() -> None:
    """Dispatch to the empty-state fallback, error state, or results state."""
    if st.session_state.pipeline_result is None:
        st.info("Run an analysis from the Overview tab to see AI Insights.")
        return

    st.title("AI Insights")
    provider_label = st.session_state.get("llm_provider_label")
    model_name = st.session_state.get("llm_model_name")
    if provider_label and model_name:
        st.caption(
            f"AI-generated executive summary · Powered by `{model_name}` · "
            f"{provider_label}"
        )
    else:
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


def _load_llm_config() -> tuple:
    """Load LLM config from the active profile in TOML + secrets.

    Reads the active profile from ``.streamlit/llm_config.toml``, resolves
    the API key from ``st.secrets`` using the profile's
    ``api_key_secret_name``, and builds the config. Returns
    ``(LLMConfig, adapter_name, provider_label)`` tuple.

    Never raises on missing secrets file — treats that as an empty key,
    which surfaces as ``LLMConfigError`` from ``LLMConfig.__post_init__``
    (caught by the caller's except block).
    """
    profile = load_llm_profile()
    secret_name = profile["api_key_secret_name"]
    try:
        api_key = st.secrets[secret_name]
    except Exception:
        # KeyError if key missing; FileNotFoundError/StreamlitSecretNotFoundError
        # if secrets.toml doesn't exist at all. Either way → empty key →
        # LLMConfigError from LLMConfig.__post_init__.
        api_key = ""
    return build_llm_config(profile, api_key)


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


def _render_sections(sections: InsightsResponse) -> None:
    """Render the Overview, Key Risks, and Recommended Actions sections.

    :param sections: The parsed ``InsightsResponse`` for the current run.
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

    try:
        llm_config, adapter_name, _provider_label = _load_llm_config()
        provider = get_provider(llm_config, adapter_name)
        reply = provider.send_chat_message(
            st.session_state.chat_context,
            st.session_state.chat_history[:-1],
            user_message,
            llm_config,
        )
    except (LLMError, LLMConfigError) as exc:
        _logger.warning(
            "AI Insights chat failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        reply = _user_facing_error(exc)

    st.session_state.chat_history.append({"role": "model", "text": reply})
    chat_container.chat_message("model", avatar="🩺").write(reply)
