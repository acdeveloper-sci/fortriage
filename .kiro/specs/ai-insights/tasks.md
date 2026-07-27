# Implementation Plan: AI Insights

## Overview

Convert the feature design into a series of prompts for a code-generation LLM
that will implement each step with incremental progress. Each prompt builds
on the previous prompts, ending with the "AI Insights" nav entry enabled in
`app.py` and wired end-to-end from a successful pipeline run through to the
rendered KPI row + 3 text sections. The chat sub-feature is fully built but
stays behind a config flag (`AI_INSIGHTS_CHAT_ENABLED = False`) per the
design — no UI entry point for it ships enabled in this spec. All code is
Python, in the project's existing flat `fortriage/` package layout, with
`gemini_client.py` as the single Port/Adapter boundary to the provider SDK.

## Tasks

- [ ] 1. Set up dependencies, config, and external prompt resources
  - [x] 1.1 Add `google-genai` runtime dependency to `pyproject.toml`
    - Add `google-genai` to `[project.dependencies]`, pinned to an exact version (never an open range), matching the project's existing pinning convention (e.g. `forti4d @ git+...@v0.7.1`)
    - _Requirements: 11.1_
  - [x] 1.2 Extend `fortriage/config.py` with AI Insights constants
    - Add `PROMPTS_DIR` (overridable via `FORTRIAGE_PROMPTS_DIR` env var, mirroring the `FORT_SRC`/`FORT_OUT` pattern in `pipeline.py`), `AI_INSIGHTS_MODEL`, `AI_INSIGHTS_TIMEOUT_SECONDS`, `AI_INSIGHTS_CHAT_ENABLED = False`, `AI_INSIGHTS_CORE_KNOT_TOP_N`, `AI_INSIGHTS_CORE_KNOT_MIN_CC`, `AI_INSIGHTS_CORE_KNOT_MIN_FAN_IN`, `AI_INSIGHTS_COMMON_COUPLING_TOP_N`, `AI_INSIGHTS_CHAT_TOP_UNITS` — each UPPER_SNAKE_CASE, typed, with a PEP 257 docstring, grouped under a `# ──` banner
    - _Requirements: 10.2, 12.3_
  - [x] 1.3 Author the external prompt resource files under `prompts/`
    - Create `prompts/system_domain_framing.md` (one-line domain framing: legacy scientific/numerical Fortran, COMMON/EQUIVALENCE as period patterns not "bad code"), `prompts/grounding_excerpt.md` (risk threshold table, core knot definition/threshold, generic UNREACHABLE false-positive warning — never the full 6-step playbook, never per-unit specifics requiring `dep_00_ambiguities.csv`/`report_structure_analysis.csv`), `prompts/format_rules.md` (Overview: 2-3 short declarative sentences, no em-dash joins; Key Risks: bulleted, one finding per bullet; Recommended Actions: numbered 1-3 items; output language: English), `prompts/few_shot_example.md` (one worked example of the expected JSON shape), and `prompts/chat_guardrail.md` (the chat's sole safety mechanism — no `response_schema` backstop)
    - _Requirements: 10.4_
  - [x] 1.4 Implement `fortriage/prompts.py`
    - `load_prompt(name: str) -> str` reads `config.PROMPTS_DIR / name`; raise `PromptNotFoundError` (a dedicated exception type) naming the missing file when it does not exist
    - _Requirements: 10.1, 10.2, 10.3_
  - [x] 1.5 Write unit tests for `prompts.py`
    - Test `load_prompt` returns file content for an existing file and raises `PromptNotFoundError` for a missing one, using a temp directory pointed to via `FORTRIAGE_PROMPTS_DIR` rather than the real `prompts/` folder
    - _Requirements: 10.3_
  - [~] 1.6 Write a static check for hardcoded prompt content
    - **Property 11: Prompts nunca hardcodeados**
    - **Validates: Requirements 10.1, 10.4**
    - Statically scan every `.py` file under `fortriage/` (source code only, excluding `tests/`) for literal occurrences of grounding/format-rule/guardrail text (e.g. the exact risk-threshold table values, "COMMON/EQUIVALENCE", the core knot definition, or any string copied verbatim from the `prompts/*.md` files authored in task 1.3) and assert none are found outside of `prompts.load_prompt()`'s own file-reading logic — this is a fixed, finite-domain check (a known set of prompt files vs. a known set of source files), not a generative property

- [x] 2. Extend session state (`state.py`)
  - [x] 2.1 Add AI Insights keys to `state._defaults()`
    - Add `ai_insights_result: None`, `ai_insights_kpis: None`, `ai_insights_error: None`, `chat_context: None`, `chat_history: []` (fresh list per call, matching the existing `overview_filters`/`excluded_filenames` fresh-mutable-container convention)
    - _Requirements: 2.4, 13.1, 13.2, 13.3_
  - [x] 2.2 Write unit test for the extended defaults and reset behavior
    - Test that `init_session_state` sets all five new keys when absent, and that `reset_session_state` resets all five back to their documented defaults even when previously populated with non-default values
    - _Requirements: 2.4, 13.3_

- [x] 3. Implement pure context-building logic (`insights_context.py`)
  - [x] 3.1 Implement `_count_direct_migration_candidates` and `_corrected_strategy_distribution`
    - Both cross-reference `Strategy` against `Reachability_Status`: any row with `Reachability_Status == "UNREACHABLE"` is excluded from the `DIRECT_MIGRATION` count and counted as `"ELIMINATE"` in the distribution, regardless of its raw `Strategy` value
    - _Requirements: 3.1, 3.2, 3.3_
  - [x] 3.2 Write property test for the Strategy/Reachability correction
    - **Property 2: Corrección Strategy vs. Reachability**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.5**
    - Generate arbitrary `report_prioritization.csv`-shaped DataFrames with `Strategy` and `Reachability_Status` combined arbitrarily (via `hypothesis.strategies`) and assert every `UNREACHABLE` row is excluded from the direct-migration count and counted as `ELIMINATE` in the distribution, for both `build_insights_context` and `build_chat_context`
  - [x] 3.3 Implement `_find_core_knots`
    - Filter rows with `CC >= config.AI_INSIGHTS_CORE_KNOT_MIN_CC` and `Fan_In >= config.AI_INSIGHTS_CORE_KNOT_MIN_FAN_IN`, sort by `CC * Fan_In` descending, return at most `config.AI_INSIGHTS_CORE_KNOT_TOP_N` items as small dicts; return `[]` when no row qualifies
    - _Requirements: 5.3_
  - [x] 3.4 Write unit tests for `_find_core_knots`
    - Test the empty-result case (no qualifying rows), the ordering (descending `CC * Fan_In`), and the `top_n` cap using a small fixture DataFrame
    - _Requirements: 5.3_
  - [x] 3.5 Implement `_summarize_common_coupling` and `_summarize_clone_concentration`
    - Both return the documented empty-but-valid shape (`[]` or `{"total_pairs": 0, "by_status": {}}`) when the input DataFrame is `.empty`, matching the defensive criterion already used in `unit_modal.py`
    - _Requirements: 5.4_
  - [x] 3.6 Write unit tests for the defensive empty-input behavior
    - Test both functions against an empty DataFrame (matching the real `common_coupling.csv`/`report_clones.csv` column shapes but zero rows) and assert no exception is raised and the documented empty shape is returned
    - _Requirements: 5.4_
  - [x] 3.7 Implement `build_insights_context`
    - Assemble `kpis` (5 KPIs, all computed in Python from `report_prioritization.csv`), `overview_data`, `risk_data`, and `strategy_distribution` exactly as specified in the design's Data Models section
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 5.2, 5.3, 5.5_
  - [x] 3.8 Write property test for "never raw CSVs"
    - **Property 5: Nunca CSVs crudos**
    - **Validates: Requirements 5.1, 5.4**
    - Generate arbitrary `PipelineResult`-shaped fixtures (arbitrary row counts and values within realistic ranges) and recursively assert every value in the returned dict is a scalar, a bounded list of small dicts, or a dict of counts — never a `pandas.DataFrame` and never a string that is a literal CSV dump
  - [x] 3.9 Implement `InsightsSections`, `InsightsParseError`, and `parse_insights_response`
    - Validate JSON shape strictly: `overview`/`key_risks` are non-empty lists of non-empty strings, `recommended_actions` has between 1 and 3 non-empty string items; wrap every parse/validation failure in `InsightsParseError`, never a raw `json`/`KeyError`/`ValueError`
    - _Requirements: 8.4, 8.5_
  - [x] 3.10 Write unit and property tests for `parse_insights_response`
    - **Property 10: `recommended_actions` acotado**
    - **Validates: Requirements 7.4, 8.4, 8.5**
    - Unit tests: valid JSON parses correctly; malformed JSON, missing keys, and empty-string list items each raise `InsightsParseError`. Property test: generate `recommended_actions` lists of arbitrary length (0 to 6) and assert the function raises `InsightsParseError` for every length outside `[1, 3]` and succeeds for every length inside it
  - [x] 3.11 Implement `build_chat_context`
    - Call `build_insights_context(result)` and extend (never recompute) it with `drilldown_summary` (top units by `Score`, cross-referenced against `report_consolidated.csv`), `executive_summary_text`, `report_explorer_summary`, and — when `insights_sections` is provided — `displayed_insights`
    - _Requirements: 6.1, 6.2, 6.3_
  - [x] 3.12 Write property test for chat-context extension
    - **Property 4: Extensión, no recomputo**
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4**
    - Generate arbitrary `PipelineResult`-shaped fixtures and assert every key present in `build_insights_context(result)` is present in `build_chat_context(result, sections)` with an identical value, for both `insights_sections=None` and a populated `InsightsSections`
  - [x] 3.13 Write property test for the "Dead code units" KPI's fidelity to Reachability_Status
    - **Property 3: KPI "Dead code units" es fiel a Reachability, no a Priority**
    - **Validates: Requirements 3.4, 4.2**
    - Generate arbitrary `report_prioritization.csv`-shaped DataFrames where `Reachability_Status == "UNREACHABLE"` and `Priority == "DEAD_CODE"` are combined independently and arbitrarily (i.e. rows exist in every combination of the two, including one true without the other) and assert `build_insights_context(result)["kpis"]["dead_code_units"]` always equals `(prioritization["Reachability_Status"] == "UNREACHABLE").sum()` exactly, never `(prioritization["Priority"] == "DEAD_CODE").sum()`

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 5. Implement the provider adapter (`gemini_client.py`)
  - [~] 5.1 Implement `LLMConfig` and `LLMError`
    - `LLMConfig` is a frozen dataclass (`api_key`, `model`, `timeout_seconds`); `LLMError` carries a generic, provider-agnostic message only — never the underlying SDK exception's text
    - _Requirements: 9.1_
  - [~] 5.2 Implement `generate_insights`
    - Build `system_instruction` by concatenating the four prompt files loaded via `prompts.load_prompt`; call the SDK with `response_mime_type="application/json"` and a `response_json_schema` requiring the three `InsightsSections` fields; catch every SDK-level exception with a single broad `except Exception` and re-raise as `LLMError`
    - _Requirements: 8.1, 9.1_
  - [~] 5.3 Implement `send_chat_message`
    - Build the request from `chat_guardrail.md` as `system_instruction`, the prior turn history, and the current user message plus serialized `Chat_Context`; never set `response_mime_type`/`response_json_schema` on this call path
    - _Requirements: 12.2, 12.4_
  - [~] 5.4 Write unit tests for `gemini_client.py` with the SDK mocked
    - **Property 7: Dos mecanismos de control distintos**
    - **Validates: Requirements 8.1, 12.4**
    - Mock `google.genai.Client` entirely (no real network calls). Assert `generate_insights` always passes a JSON `response_mime_type`/`response_json_schema` in its config and that `send_chat_message` never does. Assert every mocked SDK exception (auth error, timeout, rate-limit-shaped error) surfaces from both functions as `LLMError`, never as the original exception type
  - [~] 5.5 Write a static import-isolation check
    - **Property 6: Aislamiento del proveedor**
    - **Validates: Requirements 8.2, 8.3, 11.1, 11.4**
    - Write a test that statically inspects (via `ast` or an import-time check) `insights_context.py`, `views/ai_insights.py`, `state.py`, and `config.py` and asserts none of them import `google` or `google.genai`, in any code path — including test helper code inside those modules, not just their top-level imports

- [ ] 6. Implement `views/ai_insights.py` orchestration and rendering
  - [~] 6.1 Implement `run_insights_generation`
    - Build the insights context, call `gemini_client.generate_insights`, parse the response; on success set `ai_insights_result`/`ai_insights_kpis`/`chat_context` and clear `ai_insights_error`; on any `LLMError`/`InsightsParseError` set a generic `ai_insights_error` message and clear `ai_insights_result`/`ai_insights_kpis`; never raise out of this function
    - _Requirements: 2.1, 4.1, 4.5, 9.1, 9.2_
  - [~] 6.2 Write unit test for result/error atomicity
    - **Property 1: Atomicidad del resultado**
    - **Validates: Requirements 9.6**
    - Mock `gemini_client.generate_insights` to succeed, to raise `LLMError`, and to return malformed JSON (triggering `InsightsParseError`) across three separate test cases; assert exactly one of `ai_insights_result`/`ai_insights_error` is non-`None` after each call
  - [~] 6.3 Implement KPI row and 3-section rendering (`render`)
    - WHILE `pipeline_result` is `None`, render a fallback message. WHILE `ai_insights_error` is set, render `st.error(...)` with the generic message and a "Retry" button, and return before reading `ai_insights_kpis`/`ai_insights_result`. Otherwise render exactly 5 KPI cards followed by Overview (short sentences), Key Risks (bulleted), and Recommended Actions (numbered 1-3)
    - _Requirements: 4.1, 7.1, 7.2, 7.3, 7.4, 9.3, 9.4_
  - [~] 6.4 Write unit test for the no-fallback-content-on-error property
    - **Property 9: Sin relleno en fallo**
    - **Validates: Requirements 9.2, 9.3, 9.4, 9.5**
    - Set `ai_insights_error` to a non-`None` value and assert `render()` neither reads nor displays any of `ai_insights_kpis`/`ai_insights_result`, and that clicking the rendered "Retry" control invokes `run_insights_generation` again for the current `pipeline_result`
  - [~] 6.5 Implement the hidden chat sub-feature (UI + wiring)
    - Build the full `st.chat_message()`/`st.chat_input()` UI, appending to `chat_history` and calling `gemini_client.send_chat_message` with `chat_context`; gate the entire block behind a single `if config.AI_INSIGHTS_CHAT_ENABLED:` check, with no navigation-following behavior (fixed below the AI Insights view)
    - _Requirements: 12.1, 12.2, 12.5_
  - [~] 6.6 Write unit test for chat inactivity by construction
    - **Property 8: Chat inactivo por construcción**
    - **Validates: Requirements 12.3**
    - With `config.AI_INSIGHTS_CHAT_ENABLED = False`, assert `render()` completes without invoking `st.chat_input`/`st.chat_message` (verified via mocking those Streamlit functions and asserting zero calls)

- [~] 7. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 8. Wire AI Insights into the existing analysis flow and navigation
  - [~] 8.1 Trigger `run_insights_generation` from `views/overview.py::_run_analysis`
    - Immediately after `pipeline_result`/`last_run_completed_at`/`run_id` are set on a successful run, call `ai_insights.run_insights_generation(result)` inside the same `try` block that already sets those keys (before the existing `finally` clears `analysis_in_progress`)
    - _Requirements: 2.1, 2.2_
  - [~] 8.2 Write unit test for single-invocation-per-run behavior
    - Mock `run_pipeline` and `ai_insights.run_insights_generation`; assert the latter is called exactly once after a successful analysis run, and assert a subsequent rerun of `overview.render()` (with `pipeline_result` already set) does not call it again
    - _Requirements: 2.2, 2.3_
  - [~] 8.3 Enable the "AI Insights" nav entry and register the view dispatcher in `app.py`
    - Change the "AI Insights" `st.button` from permanently `disabled=True` to `disabled=pipeline_result_is_none` (matching Drill-down/Executive Summary/Report Explorer); on click set `current_view = "ai_insights"`; add `"ai_insights": ai_insights.render` to `_VIEW_DISPATCH`
    - _Requirements: 1.1, 1.2, 1.3, 1.4_
  - [~] 8.4 Write unit test for AI Insights nav gating and dispatch
    - Test that the "AI Insights" entry is disabled while `pipeline_result is None` and enabled once it is set, that clicking it while disabled leaves `current_view` unchanged, and that clicking it while enabled sets `current_view` to `"ai_insights"` and dispatches to `ai_insights.render`
    - _Requirements: 1.1, 1.2, 1.3, 1.4_
  - [~] 8.5 Write unit test for "New Analysis" reset of AI Insights state
    - Populate `ai_insights_result`/`ai_insights_error`/`chat_context` with non-default values, click "New Analysis", and assert all are reset to their documented defaults alongside the existing keys already covered by the prior spec's reset test
    - _Requirements: 2.4, 13.3_

- [~] 9. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- All code is Python, matching the project's existing flat `fortriage/` package layout, snake_case module naming, and the Port/Adapter boundary pattern already established by `pipeline.py` — `gemini_client.py` is the only new module of that kind, and the only one permitted to import the provider SDK (task 5.5 enforces this statically).
- Property-based tests use `hypothesis` (already a dev dependency per the prior spec) and correspond one-to-one with the numbered Correctness Properties in `design.md`; each is annotated with its property number and the requirement clauses it validates.
- Properties 1, 6, 8, 9, and 11 are validated with targeted unit/example tests rather than generative property tests, since their input domains are effectively finite (three fixed exit paths, a fixed set of module files to statically scan, one boolean config flag, one boolean error-state condition, and a fixed set of source files checked against a fixed set of prompt files) — consistent with the design's own Testing Strategy section.
- The chat sub-feature (task 6.5) is fully implemented per the design's explicit "construct it, keep it disabled" requirement — it is not a stub, and no follow-up task is needed to build it later, only to flip `AI_INSIGHTS_CHAT_ENABLED` and validate the guardrail independently (explicitly out of scope for this spec).
- Checkpoints ensure incremental validation; ask the user if questions arise at any checkpoint.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "2.1"] },
    { "id": 1, "tasks": ["1.4", "2.2"] },
    { "id": 2, "tasks": ["1.5", "3.1", "3.3", "3.5"] },
    { "id": 3, "tasks": ["3.2", "3.4", "3.6", "3.7"] },
    { "id": 4, "tasks": ["3.8", "3.9", "3.13"] },
    { "id": 5, "tasks": ["3.10", "3.11"] },
    { "id": 6, "tasks": ["3.12"] },
    { "id": 7, "tasks": ["5.1"] },
    { "id": 8, "tasks": ["5.2", "5.3"] },
    { "id": 9, "tasks": ["5.4", "5.5"] },
    { "id": 10, "tasks": ["6.1"] },
    { "id": 11, "tasks": ["6.2", "6.3", "6.5"] },
    { "id": 12, "tasks": ["6.4", "6.6", "1.6"] },
    { "id": 13, "tasks": ["8.1", "8.3"] },
    { "id": 14, "tasks": ["8.2", "8.4", "8.5"] }
  ]
}
```
