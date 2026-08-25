# Design: LLM Provider Abstraction

## Overview

`gemini_client.py` is the sole LLM integration module. While consumers
(`ai_insights.py`, `insights_context.py`) are correctly decoupled from
the provider SDK, the module itself is 100% coupled to `google.genai`.
Adding a second provider (Groq, OpenAI, Azure) requires rewriting the
entire module. Changing the *mechanism* for the same provider (SDK native
vs HTTP generic) also requires rewriting.

The project needs agnosticism on **two orthogonal axes**:

1. **Provider axis**: which service (Gemini, Groq, OpenAI, Azure, future)
2. **Mechanism axis**: how it's reached (native SDK, Chat Completions API
   over HTTP, Responses API over HTTP, or any future protocol)

**Technical finding**: Google AI Studio/Gemini exposes an OpenAI-compatible
endpoint at `https://generativelanguage.googleapis.com/v1beta/openai/`
supporting `chat/completions` with `response_format: {"type": "json_schema", ...}`
for structured output. This means Gemini can be reached via either its native
SDK or via the HTTP generic plug — the architecture must support both without
forcing a choice at design time.

## Architecture

### Module Layout

```
fortriage/
├── llm/
│   ├── __init__.py              ← re-exports: LLMProvider, LLMConfig, LLMError,
│   │                              LLMConfigError, InsightsResponse, get_provider
│   ├── protocol.py              ← Protocol + LLMConfig + LLMError + LLMConfigError
│   ├── schema.py                ← InsightsResponse (Pydantic model, source of truth)
│   ├── factory.py               ← get_provider() + _ADAPTERS registry
│   ├── gemini_native.py         ← GeminiNativeAdapter (SDK google.genai)
│   ├── chat_completions.py      ← ChatCompletionsPlug (HTTP POST /chat/completions)
│   └── responses_api.py         ← ResponsesAPIPlug (HTTP POST /responses)
├── gemini_client.py             ← DELETED after migration
├── insights_context.py          ← InsightsSections removed, uses InsightsResponse
├── views/ai_insights.py         ← imports from fortriage.llm, not gemini_client
```

### Adapter Selection (Two-Axis Independence)

The choice of which adapter backs which provider is a **config decision**,
not a code decision. Switching Gemini from native SDK to the HTTP plug (or
vice versa) requires changing one line in `llm_config.toml` — zero Python
changes.

| Adapter Class | Mechanism | Required `extra` keys | Verified providers |
|---|---|---|---|
| `GeminiNativeAdapter` | SDK `google.genai` | *(none)* | Gemini (current production) |
| `ChatCompletionsPlug` | HTTP `POST {base_url}/chat/completions` | `base_url` | Gemini (compat layer), Groq*, OpenAI†, Azure† |
| `ResponsesAPIPlug` | HTTP `POST {base_url}/responses` | `base_url` | Groq (verified in external harness) |

*Groq via Chat Completions: pending verification in-project (expected to work).
†OpenAI/Azure: pending verification (no test credentials this sprint).*

## Data Flow

### `generate_insights` path

```
ai_insights.py
  → get_provider(config, adapter_name)   [factory.py]
  → provider.generate_insights(context, config)
      → adapter builds request using InsightsResponse.model_json_schema()
        (pruned to provider's JSON Schema subset)
      → adapter sends request (SDK call or HTTP POST)
      → adapter receives raw JSON text
      → returns raw JSON text
  → InsightsResponse.model_validate_json(raw_text)   [schema.py]
  → render sections
```

### `send_chat_message` path

```
ai_insights.py
  → provider.send_chat_message(context, history, user_msg, config)
      → adapter builds request (system instruction from prompts + history + message)
      → adapter sends request
      → adapter receives free-text reply
      → returns reply string
  → render in chat UI
```

### Factory construction (at app startup / on config change)

```
ai_insights.py::_load_llm_config()
  → reads llm_config.toml for adapter name, model, timeout, extra
  → reads st.secrets for api_key
  → constructs LLMConfig
  → calls get_provider(config, adapter_name)
      → factory looks up adapter class in _ADAPTERS registry
      → adapter.__init__(config) validates extra keys [fail-fast]
      → returns LLMProvider instance
```

## Interfaces

### Protocol (Port)

```python
class LLMProvider(Protocol):
    """Contract that ALL adapters fulfill, regardless of mechanism."""

    def generate_insights(self, context: dict, config: LLMConfig) -> str: ...
    def send_chat_message(
        self, context: dict, history: list[dict], user_message: str, config: LLMConfig
    ) -> str: ...
```

Consumers depend **only** on `LLMProvider`, `LLMConfig`, `LLMError`,
`LLMConfigError`, and `InsightsResponse`. Never on any adapter class
directly.

### Factory

```python
def get_provider(config: LLMConfig, adapter_name: str) -> LLMProvider:
    """Construct the adapter identified by adapter_name.

    :raises LLMConfigError: if adapter_name is unknown or config.extra
        is missing keys required by the adapter.
    """
```

### Configuration (TOML)

```toml
# fortriage/llm_config.toml (committed, no secrets)
[llm]
adapter = "gemini_native"
model = "gemini-3.5-flash-lite"
timeout_seconds = 30.0

[llm.extra]
# Populated only when adapter requires it:
# base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
```

```toml
# .streamlit/secrets.toml (NOT committed)
GEMINI_API_KEY = "..."
# Future: GROQ_API_KEY = "..."
```

The `api_key` is read from `st.secrets` at runtime (existing pattern
preserved), never stored in `llm_config.toml`.

## Data Models

### `LLMConfig`

```python
@dataclass(frozen=True)
class LLMConfig:
    api_key: str
    model: str
    timeout_seconds: float
    extra: dict[str, Any] = field(default_factory=dict)
```

- Universal fields: `api_key`, `model`, `timeout_seconds`.
- `extra`: extensibility point — adapter-specific params live here.
  Each adapter validates its required keys at construction, not at
  call time.

### `InsightsResponse` (Pydantic — replaces `InsightsSections` + `_INSIGHTS_RESPONSE_SCHEMA` + `parse_insights_response`)

```python
from pydantic import BaseModel, Field

class InsightsResponse(BaseModel):
    overview: list[str] = Field(..., min_length=1)
    key_risks: list[str] = Field(..., min_length=1)
    recommended_actions: list[str] = Field(..., min_length=1, max_length=3)
```

**Single source of truth** for:
- Schema generation: `InsightsResponse.model_json_schema()`
- Response validation: `InsightsResponse.model_validate_json(raw_text)`
- Type in consumer code: replaces `InsightsSections` everywhere

### Schema Pruning (per adapter, dedicated task)

Each adapter transforms `InsightsResponse.model_json_schema()` into the
subset its provider actually supports:

| Adapter | Pruning |
|---|---|
| `GeminiNativeAdapter` | Add `propertyOrdering`; map to `google.genai.types` format |
| `ChatCompletionsPlug` | Wrap in `{"type": "json_schema", "json_schema": {"name": "insights_response", "schema": {...}}}` |
| `ResponsesAPIPlug` | Evaluate if schema enforcement available; if not, rely on prompt + post-validation via `InsightsResponse.model_validate_json()` |

Each pruning has a **dedicated test** verifying output against the
provider's documented JSON Schema subset.

### ResponsesAPIPlug: Structured Output Verification Record

The external harness (`main_production.py`) verified `ResponsesAPIPlug`
against Groq for **free-text generation only** — it never tested
`response_format` / schema-forced output against `/responses`. As of this
design, it is **unknown** whether Groq's `/responses` endpoint supports
schema enforcement at the protocol level.

Two possible outcomes at implementation time:

1. **Schema enforcement works**: Groq accepts a JSON schema in the
   `/responses` request and returns structurally guaranteed output.
   `ResponsesAPIPlug.generate_insights()` uses it directly.
2. **Fallback to prompt + post-validation**: Groq does not support schema
   enforcement on `/responses`. The adapter relies on prompt instructions
   to request JSON, then validates the raw text via
   `InsightsResponse.model_validate_json()`. Non-conforming responses
   raise `InsightsParseError`.

**Requirement**: The schema pruning test for `ResponsesAPIPlug` must
**record which outcome was real** — not just pass/fail. The test
docstring and/or a note in this Design doc (updated post-implementation)
must explicitly state whether Groq's `/responses` uses schema enforcement
or the prompt+validation fallback. This is relevant to the guarantee
level comparison vs Gemini's `response_json_schema` and impacts
reliability expectations for `generate_insights` under this adapter.
## Error Handling

### Exception Hierarchy

| Exception | Scope | When raised |
|---|---|---|
| `LLMConfigError(Exception)` | Configuration | Adapter construction: missing `extra` keys, unknown adapter name, empty API key detected before any network call |
| `LLMError(Exception)` | Runtime | Any API failure: auth, rate limit, timeout, transport error, empty response. Normalized text — never leaks provider name/details |
| `InsightsParseError(Exception)` | Validation | `InsightsResponse.model_validate_json()` fails (malformed JSON, missing keys, constraint violations). Wraps Pydantic `ValidationError` |

### Error Flow

```
adapter call
  → SDK/HTTP exception  → caught → raise LLMError("generic message")
  → empty response      → raise LLMError("Empty response")

InsightsResponse.model_validate_json(raw)
  → ValidationError → caught → raise InsightsParseError(details)
```

`LLMConfigError` is **never** caught silently — it indicates a deployment
misconfiguration that must be fixed, not retried.

## Unit Testing Strategy

### Per-adapter tests

Each adapter has:
1. **Construction validation test**: verifies `LLMConfigError` raised when
   required `extra` keys are missing.
2. **Schema pruning test**: verifies the pruned schema matches the
   provider's documented subset (not just Pydantic's canonical output).
3. **Happy-path mock test**: mocks the SDK/HTTP layer, verifies correct
   request construction and response parsing.
4. **Error normalization test**: verifies all SDK/HTTP exceptions are
   caught and re-raised as `LLMError`.

### Schema tests

1. **Round-trip test**: `InsightsResponse.model_json_schema()` →
   generate sample JSON conforming to it →
   `InsightsResponse.model_validate_json(sample)` succeeds.
2. **Constraint tests**: verify `min_length`, `max_length` on
   `recommended_actions` are enforced by validation.
3. **Reject malformed**: verify various malformed inputs raise
   `ValidationError` (caught as `InsightsParseError` at boundary).

### Factory tests

1. **Known adapter**: factory returns correct class.
2. **Unknown adapter**: factory raises `LLMConfigError`.
3. **Config passthrough**: `extra` dict reaches adapter unchanged.

### Integration contract test (optional, requires credentials)

A single end-to-end test per verified adapter (gated behind
`@pytest.mark.skipif(not os.getenv("GEMINI_API_KEY"))`) that sends a
real request and validates the response via `InsightsResponse`.

## Dependencies

| Package | Status | Action |
|---|---|---|
| `pydantic` | Installed (transitive via Streamlit, confirmed in `uv.lock`) | Add as explicit dependency in `pyproject.toml` |
| `requests` | Installed (transitive via Streamlit) | Add as explicit dependency in `pyproject.toml` (used by HTTP plugs) |
| `google-genai` | Already explicit | No change |

## Migration Path

1. Build `fortriage/llm/` package with all types, adapters, factory.
2. Migrate `ai_insights.py` imports from `fortriage.gemini_client` to
   `fortriage.llm`.
3. Replace `InsightsSections` with `InsightsResponse` in
   `insights_context.py` and all consumers.
4. Remove `parse_insights_response()` (replaced by Pydantic validation
   inside the view/orchestration layer).
5. **Migrate existing tests**: All tests currently referencing
   `gemini_client.py` (`test_gemini_client.py`, `test_ai_insights.py`
   mocks of `fortriage.gemini_client`, `test_provider_isolation.py`,
   etc.) must be migrated/adapted to target the new `fortriage.llm`
   adapters **before** the old module is deleted. Coverage that existed
   for `gemini_client` must map 1:1 to equivalent coverage on
   `GeminiNativeAdapter` (or whichever adapter inherits that behavior).
   This is a dedicated task, not a side-effect of deletion.
6. Delete `gemini_client.py` — only after step 5 confirms all prior
   coverage is preserved or superseded by new adapter tests.
7. Add `pydantic`, `requests` as explicit dependencies in `pyproject.toml`.
8. Add `fortriage/llm_config.toml` with default config (Gemini native,
   preserving current production behavior as default).

## Exclusions (not in scope)

- Prompt loading mechanism (`prompts.py`) — unchanged.
- `insights_context.build_insights_context()` / `build_chat_context()` —
  unchanged (produce the `dict` consumed by adapters).
- OpenAI/Azure adapter verification (no test credentials).
- Async — all calls remain synchronous.
- `history` format (`list[{"role", "text"}]`) — unchanged.
