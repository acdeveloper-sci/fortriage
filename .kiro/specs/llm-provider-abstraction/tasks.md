# Tasks: LLM Provider Abstraction

## Task 1: Core types (`protocol.py`, `schema.py`)

**Files**: `fortriage/llm/__init__.py`, `fortriage/llm/protocol.py`,
`fortriage/llm/schema.py`

- [x] Create `fortriage/llm/` package with `__init__.py`.
- [x] Implement `LLMConfig` dataclass (frozen, with `extra: dict[str, Any]`).
- [x] Implement `LLMError(Exception)` and `LLMConfigError(Exception)`.
- [x] Implement `LLMProvider` Protocol with the two method signatures.
  Decorated with `@runtime_checkable` so `isinstance` checks (FR-1.2)
  work at runtime.
- [x] Implement `InsightsResponse` Pydantic BaseModel with field constraints
  (`overview` min 1, `key_risks` min 1, `recommended_actions` 1-3).
- [x] Verify `InsightsResponse.model_json_schema()` generates valid JSON Schema.
- [x] Write tests: round-trip validation, constraint enforcement, malformed
  rejection.
- [x] `__init__.py` re-exports: `LLMProvider`, `LLMConfig`, `LLMError`,
  `LLMConfigError`, `InsightsResponse`.

**Validates**: FR-1, FR-2.1, FR-3, FR-5

---

## Task 2: `GeminiNativeAdapter`

**Files**: `fortriage/llm/gemini_native.py`

- [x] Implement `GeminiNativeAdapter` class satisfying `LLMProvider`.
- [x] `__init__(config: LLMConfig)` — no required `extra` keys for this
  adapter (api_key validation handled by `LLMConfig.__post_init__`).
- [x] `generate_insights()` — port logic from current `gemini_client.py`:
  system instruction assembly, `response_json_schema` with pruned schema
  (add `propertyOrdering`), response text extraction.
- [x] `send_chat_message()` — port logic from current `gemini_client.py`:
  guardrail prompt, history mapping to `types.Content`, free-text response.
- [x] Schema pruning: implement `_prune_schema_for_gemini()` that transforms
  `InsightsResponse.model_json_schema()` into Gemini's format.
- [x] All exceptions caught and re-raised as `LLMError`.
- [x] Write tests: schema pruning output, happy-path mock (mock
  `genai.Client`), error normalization.

**Validates**: FR-4.1, FR-4.4, FR-4.5, FR-6.1, FR-6.2, FR-6.5

---

## Task 3: `ChatCompletionsPlug`

**Files**: `fortriage/llm/chat_completions.py`

- [x] Implement `ChatCompletionsPlug` class satisfying `LLMProvider`.
- [x] `__init__(config: LLMConfig)` — validates `extra["base_url"]` exists,
  raises `LLMConfigError` if missing (api_key already validated by
  `LLMConfig.__post_init__`).
- [x] `generate_insights()` — HTTP POST to `{base_url}/chat/completions` with
  `response_format: {"type": "json_schema", ...}` envelope containing
  pruned schema, system instruction in messages, context as user message.
- [x] `send_chat_message()` — HTTP POST to `{base_url}/chat/completions` with
  system instruction (guardrail), history as messages array, free-text
  response extraction.
- [x] Schema pruning: implement `_prune_schema_for_chat_completions()` that
  wraps `InsightsResponse.model_json_schema()` in OpenAI envelope format.
- [x] Timeout via `requests.post(..., timeout=config.timeout_seconds)`.
- [x] All HTTP/request exceptions caught and re-raised as `LLMError`.
- [x] Write tests: construction validation (`LLMConfigError` on missing
  `base_url`), schema pruning output, happy-path mock
  (`unittest.mock.patch("requests.post")`), error normalization
  (HTTP 4xx/5xx, timeout, connection error).

**Validates**: FR-4.2, FR-4.4, FR-4.5, FR-6.1, FR-6.3, FR-6.5

---

## Task 4: `ResponsesAPIPlug`

**Files**: `fortriage/llm/responses_api.py`

- [x] Implement `ResponsesAPIPlug` class satisfying `LLMProvider`.
- [x] `__init__(config: LLMConfig)` — validates `extra["base_url"]` exists,
  raises `LLMConfigError` if missing (api_key already validated by
  `LLMConfig.__post_init__`).
- [x] `generate_insights()` — HTTP POST to `{base_url}/responses` with
  `input` (context as JSON string), `instructions` (system prompt),
  `model`. Schema enforcement if provider supports it; otherwise prompt
  instructs JSON output + post-validation via
  `InsightsResponse.model_validate_json()`.
- [x] `send_chat_message()` — HTTP POST to `{base_url}/responses` with
  `input` (context + history + user message formatted), `instructions`
  (guardrail), free-text response extraction.
- [x] Response parsing: implement `_extract_text_from_response(payload)` —
  hardened version of `main_production.py`'s `_get_text_response`,
  normalized to raise `LLMError` on unexpected payload shape.
- [x] Schema pruning: implement `_prune_schema_for_responses_api()` —
  evaluate Groq's `/responses` schema support; document outcome in test
  docstring (FR-6.6).
- [x] All HTTP/request exceptions caught and re-raised as `LLMError`.
- [x] Write tests: construction validation (missing `base_url` →
  `LLMConfigError`), schema pruning with explicit outcome documentation
  (schema enforced vs fallback), happy-path mock, error normalization,
  response extraction edge cases.

**Validates**: FR-4.3, FR-4.4, FR-4.5, FR-6.1, FR-6.4, FR-6.5, FR-6.6

---

## Task 5: Factory and configuration

**Files**: `fortriage/llm/factory.py`, `.streamlit/llm_config.toml`,
`fortriage/llm/__init__.py` (add `get_provider` export)

- [x] Implement `get_provider(config: LLMConfig, adapter_name: str)` with
  `_ADAPTERS` registry mapping names to classes.
- [x] Unknown `adapter_name` raises `LLMConfigError`.
- [x] Create `.streamlit/llm_config.toml` with default config:
  `adapter = "gemini_native"`, `model = "gemini-3.5-flash-lite"`,
  `timeout_seconds = 30.0`.
- [x] Implement config loading utility that reads `llm_config.toml` +
  `st.secrets` and produces `LLMConfig`.
- [x] Write tests: known adapter returns correct class, unknown adapter
  raises `LLMConfigError`, `extra` dict passthrough.

**Validates**: FR-7, FR-8

---

## Task 6: Consumer migration (`ai_insights.py`, `insights_context.py`)

**Files**: `fortriage/views/ai_insights.py`, `fortriage/insights_context.py`

- [x] Replace `from fortriage.gemini_client import ...` with
  `from fortriage.llm import ...` in `ai_insights.py`.
- [x] Replace `_load_llm_config()` to read from `llm_config.toml` + secrets
  and call `get_provider()`.
- [x] Replace `InsightsSections` with `InsightsResponse` in `ai_insights.py`
  (consumer side). `InsightsSections`, `InsightsParseError`, and
  `parse_insights_response()` remain in `insights_context.py` for now —
  their removal is deferred to Task 7 (alongside the tests that still
  reference them).
- [x] Replace `parse_insights_response(json_text)` usage with
  `InsightsResponse.model_validate_json(json_text)` (catching
  `ValidationError` → generic error) in `ai_insights.py`.
- [x] Verify `build_chat_context()` still works with `InsightsResponse`
  (duck-type compatible via `Any` annotation).
- [x] Run full test suite — all existing behavior must be preserved.

**Validates**: FR-1.3, FR-5.3, FR-5.4, FR-9, FR-10

---

## Task 7: Test migration + legacy symbol removal

**Files**: `tests/test_gemini_client.py` → adapt/rename,
`tests/test_ai_insights.py` mock paths, `tests/test_provider_isolation.py`,
`tests/test_insights_context.py`, `fortriage/insights_context.py`

- [x] Inventory all tests currently importing/mocking `fortriage.gemini_client`.
- [x] For each test, determine which adapter it maps to (most →
  `GeminiNativeAdapter`).
- [x] Migrate test logic: update import paths, mock targets, assertion
  patterns to match new `fortriage.llm` structure.
- [x] Remove `InsightsSections` dataclass from `insights_context.py` (replaced
  by `InsightsResponse` in `fortriage.llm.schema`).
- [x] Remove `InsightsParseError` from `insights_context.py` (validation now
  handled by Pydantic `ValidationError`, caught at the consumer layer).
- [x] Remove `parse_insights_response()` from `insights_context.py` (replaced
  by `InsightsResponse.model_validate_json()`).
- [x] Update `tests/test_insights_context.py` to remove tests that target the
  removed symbols, or migrate them to test `InsightsResponse` validation
  (already covered in `test_llm_core_types.py`).
- [x] Verify 1:1 coverage mapping — no test deleted without equivalent
  replacement.
- [x] Run full test suite — 0 failures, 0 coverage regression.

**Validates**: FR-9.2, FR-9.3

---

## Task 8: Cleanup and dependency formalization

**Files**: `fortriage/gemini_client.py` (delete), `pyproject.toml`

- [x] Confirm all tests pass and no imports reference `gemini_client`.
- [x] Delete `fortriage/gemini_client.py`.
- [x] Add `pydantic` as explicit dependency in `pyproject.toml`.
- [x] Add `requests` as explicit dependency in `pyproject.toml`.
- [x] Run `uv sync` to verify lock file consistency.
- [x] Run full test suite — final green.

**Validates**: FR-9.1, FR-9.4

---

## Execution Order

Tasks 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 (strictly sequential —
each builds on the previous).

## Commit Strategy

One commit per task (8 commits total). Each commit leaves the test suite
green — no intermediate broken state.
