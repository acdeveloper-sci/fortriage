# Requirements: LLM Provider Abstraction

## Functional Requirements

### FR-1: Protocol contract

- FR-1.1: A `LLMProvider` Protocol defines exactly two methods:
  `generate_insights(context: dict, config: LLMConfig) -> str` and
  `send_chat_message(context: dict, history: list[dict], user_message: str, config: LLMConfig) -> str`.
- FR-1.2: All adapter classes satisfy the `LLMProvider` Protocol at the
  type-checking level (verified by `isinstance` or `typing.runtime_checkable`).
- FR-1.3: Consumer modules (`ai_insights.py`, `insights_context.py`) import
  only from `fortriage.llm`, never from any adapter module directly.

### FR-2: LLMConfig with extensibility

- FR-2.1: `LLMConfig` is a frozen dataclass with fields: `api_key: str`,
  `model: str`, `timeout_seconds: float`, `extra: dict[str, Any]`.
- FR-2.2: `extra` carries adapter-specific parameters (e.g. `base_url`).
- FR-2.3: Each adapter validates its required `extra` keys at construction
  (`__init__`), not at call time.
- FR-2.4: Missing required `extra` keys raise `LLMConfigError`, not
  `LLMError`.
- FR-2.5: `LLMConfig.__post_init__` validates that `api_key` is non-empty
  (not `None`, not empty string, not whitespace-only), raising
  `LLMConfigError` at construction. This is a single-point validation —
  adapters never re-check `api_key`. This is a deliberate change from the
  prior behavior where an empty key was detected inside the SDK call and
  surfaced as `LLMError`.

### FR-3: Exception hierarchy

- FR-3.1: `LLMConfigError` is raised only for configuration problems
  (missing keys, unknown adapter name, empty API key before any network
  call).
- FR-3.2: `LLMError` is raised only for runtime API failures (auth, rate
  limit, timeout, transport, empty response).
- FR-3.3: `LLMError` messages never contain provider-identifying text.
- FR-3.4: `InsightsParseError` is raised when
  `InsightsResponse.model_validate_json()` fails. Wraps Pydantic
  `ValidationError`.

### FR-4: Adapters

- FR-4.1: `GeminiNativeAdapter` uses the `google.genai` SDK to reach
  Google AI Studio. Does not require `base_url` in `extra`.
- FR-4.2: `ChatCompletionsPlug` sends HTTP POST to
  `{extra["base_url"]}/chat/completions`. Requires `base_url` in `extra`.
- FR-4.3: `ResponsesAPIPlug` sends HTTP POST to
  `{extra["base_url"]}/responses`. Requires `base_url` in `extra`.
- FR-4.4: All three adapters implement both `generate_insights` and
  `send_chat_message` fully (no partial implementations).
- FR-4.5: All three adapters normalize all SDK/HTTP exceptions to
  `LLMError`.

### FR-5: InsightsResponse (Pydantic)

- FR-5.1: `InsightsResponse` is a Pydantic `BaseModel` with fields:
  `overview: list[str]` (min 1 item), `key_risks: list[str]` (min 1 item),
  `recommended_actions: list[str]` (1-3 items).
- FR-5.2: `InsightsResponse.model_json_schema()` is the single source of
  truth for the JSON schema sent to providers.
- FR-5.3: `InsightsResponse.model_validate_json(raw_text)` replaces the
  manual `parse_insights_response()` function.
- FR-5.4: `InsightsResponse` replaces `InsightsSections` as the type used
  throughout the application.

### FR-6: Schema pruning

- FR-6.1: Each adapter transforms `InsightsResponse.model_json_schema()`
  into the subset its target provider supports before sending.
- FR-6.2: `GeminiNativeAdapter` adds `propertyOrdering` and maps to
  `google.genai.types` format.
- FR-6.3: `ChatCompletionsPlug` wraps the schema in the OpenAI
  `response_format` envelope (`{"type": "json_schema", ...}`).
- FR-6.4: `ResponsesAPIPlug` uses schema enforcement if the provider
  supports it, otherwise falls back to prompt + post-validation.
- FR-6.5: Each adapter's pruning logic has a dedicated test verifying
  output against the provider's documented JSON Schema subset.
- FR-6.6: `ResponsesAPIPlug`'s schema pruning test records explicitly
  (in docstring) whether Groq uses schema enforcement or the fallback
  path.

### FR-7: Factory

- FR-7.1: `get_provider(config: LLMConfig, adapter_name: str)` returns an
  `LLMProvider` instance of the adapter matching `adapter_name`.
- FR-7.2: Unknown `adapter_name` raises `LLMConfigError`.
- FR-7.3: The adapter registry maps string names to classes:
  `"gemini_native"`, `"chat_completions"`, `"responses_api"`.

### FR-8: Configuration

- FR-8.1: Non-secret LLM config lives in `fortriage/llm_config.toml`
  (committed to repo).
- FR-8.2: Secrets (`api_key`) are read from `st.secrets` at runtime
  (existing pattern), never from `llm_config.toml`.
- FR-8.3: Changing the active adapter requires editing only
  `llm_config.toml` — zero Python code changes.
- FR-8.4: Default config preserves current production behavior
  (`adapter = "gemini_native"`, model = `gemini-3.5-flash-lite`).

### FR-9: Migration

- FR-9.1: `gemini_client.py` is deleted after migration.
- FR-9.2: All existing tests referencing `gemini_client.py` are
  migrated/adapted to `fortriage.llm` adapters **before** deletion.
- FR-9.3: Coverage previously held by `gemini_client` tests maps 1:1 to
  equivalent coverage on the new adapter(s).
- FR-9.4: `pydantic` and `requests` are added as explicit dependencies in
  `pyproject.toml`.

### FR-10: Behavioral preservation

- FR-10.1: After migration, the application behavior with the default
  config (Gemini native) is identical to the current behavior.
- FR-10.2: Prompt loading (`prompts.py`) is unchanged.
- FR-10.3: `insights_context.build_insights_context()` and
  `build_chat_context()` are unchanged in signature and behavior.
- FR-10.4: The `history` format (`list[{"role", "text"}]`) is unchanged.

## Non-Functional Requirements

- NFR-1: No async introduced — all calls remain synchronous.
- NFR-2: No new external services called without explicit user
  authorization (adapter selection is config-driven).
- NFR-3: All code passes `ruff check` and `ruff format --check`.
