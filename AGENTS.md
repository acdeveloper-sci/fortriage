# AGENTS.md — ForTriage

AI coding agent reference for this repository. Assumes Python + Git
knowledge. Read this before making any change.

---

## Project overview

ForTriage is a Streamlit dashboard that wraps **Forti4D**, an external CLI
tool that audits legacy Fortran codebases. Users upload Fortran sources,
run the analysis, and explore prioritized results with AI-generated insights.

- Runtime: Python ≥ 3.10, Streamlit 1.60.0 (pinned — do not upgrade)
- Package manager: **uv** only. Never use `pip install` or `pip freeze`.
- Entry point: `streamlit_app.py` → `fortriage/app.py`

---

## Build and run commands

```bash
uv sync                                   # install / update dependencies
uv run streamlit run streamlit_app.py     # run the app locally
uv run pytest                             # run all tests (must pass at 100%)
uv run ruff check                         # lint (zero findings required)
uv run ruff format                        # auto-format
uv add <package>                          # add a dependency
```

**Before committing:** `uv run pytest` and `uv run ruff check` must both
pass with zero findings.

---

## Repository layout

```
fortriage/                 ← Python package
  config.py                ← ALL constants (strings, thresholds, colors)
  state.py                 ← session_state keys and defaults
  pipeline.py              ← only entry point to Forti4D subprocess
  insights_context.py      ← builds the LLM input dict from PipelineResult
  prompts.py               ← loads prompt files from prompts/
  theme.py                 ← global CSS injected via st.html
  llm/                     ← LLM provider abstraction layer
  components/              ← reusable Streamlit widgets
  views/                   ← one render() function per tab
.streamlit/
  config.toml              ← Streamlit theme (committed)
  llm_config.toml          ← LLM provider profiles (committed, no secrets)
  secrets.toml             ← API keys — NOT committed, create locally
prompts/                   ← LLM prompt .md files (committed)
tests/                     ← pytest test suite (~260 tests)
  fixtures/fixtures.zip    ← sample Fortran corpus for demo
```

---

## Hard architecture rules

These are non-negotiable. Violating them breaks the design contract.

1. **`pipeline.py` is the only module that calls Forti4D.**
   No other module may import `subprocess` or invoke the `forti4d` CLI.
   The public API is `run_pipeline(source_dir: Path) -> PipelineResult`.

2. **`fortriage/llm/` is the only module that calls any LLM provider.**
   `views/ai_insights.py` is the only consumer, and it imports only
   `LLMProvider`, `LLMConfig`, `LLMError`, `InsightsResponse`,
   `get_provider`, `load_llm_profile`, `build_llm_config`.
   Never import an adapter class directly.

3. **`config.py` is the single source of truth for constants.**
   No magic strings scattered in modules. File names, thresholds, colors,
   tier ordering, flags — everything goes in `config.py`.

4. **Never modify Forti4D source.**
   Not in `fortriage/llm/`, not in `.venv/`. All workarounds go in our code.

5. **`app.py` (and any view) never calls `subprocess` directly.**
   All pipeline execution goes through `pipeline.run_pipeline()`.

---

## Coding conventions

- **Style**: PEP 8, PEP 257 docstrings (imperative mood).
- **Naming**: snake_case for modules/functions/variables; PascalCase for
  classes and dataclasses; UPPER_SNAKE_CASE for module-level constants.
- **Private helpers**: `_leading_underscore` for module-internal functions.
- **Type hints**: add where they clarify; not required everywhere.
- Style is enforced by ruff. Fix what `uv run ruff check` reports.

---

## Testing

- Framework: pytest + hypothesis (property-based).
- All tests use `unittest.mock.patch` — no live API calls in unit tests.
- Integration tests that require credentials are marked
  `@pytest.mark.skipif(not os.getenv("KEY"), reason="...")` and skipped
  in CI unless the env var is present.
- Do not delete a test without an equivalent replacement.
- The `tests/fixtures/fixtures.zip` sample corpus is used by the
  "Load sample fixtures" button in the app. Do not modify it.

---

## LLM provider configuration

Provider/model selection lives in `.streamlit/llm_config.toml` (committed).
API keys live in `.streamlit/secrets.toml` (never committed). Minimum local
setup to run AI Insights:

```toml
# .streamlit/secrets.toml
GEMINI_API_KEY = "your-google-ai-studio-key"
```

To switch providers, change `active_profile` in `llm_config.toml` — zero
Python changes needed. To add a new provider, implement `LLMProvider` in
a new file under `fortriage/llm/` and register it in `factory._ADAPTERS`.

Current verified profiles: `gemini` (default). See
`.docs/llm_integration_as_built.md` for the full state including Groq.

---

## What not to touch

- `.streamlit/secrets.toml` — never commit, never log its contents.
- `uv.lock` — never edit manually; always use `uv sync` or `uv add`.
- `tests/fixtures/fixtures.zip` — frozen sample corpus.
- Forti4D source under `.venv/` — never modify.
- Streamlit version — 1.60.0 is pinned; do not upgrade without an explicit
  decision.

---

## Further reading

- `.docs/contributor_reference.md` — contributor onboarding guide
- `.docs/llm_integration_as_built.md` — as-built LLM integration state
- `.kiro/steering/` — architecture, naming, and product rules (applied
  automatically in Kiro IDE sessions)
