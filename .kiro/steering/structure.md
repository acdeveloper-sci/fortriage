---
inclusion: always
---

# ForTriage — Project Structure

## Layout (flat, no src/)

```
fortriage/                  ← repo root
├── pyproject.toml
├── .gitignore
├── streamlit_app.py        ← entry point: `streamlit run streamlit_app.py`
└── fortriage/              ← Python package
    ├── __init__.py
    ├── config.py           ← constants (command, flags, extensions, filenames)
    ├── pipeline.py         ← isolated interface to Forti4D subprocess
    └── app.py              ← Streamlit UI wiring
```

This matches the current MVP scope (upload → run → raw table). It will need
to grow as roadmap features get built (see product.md "Not yet built"):
curated dashboard views (tier cards, drill-down, executive summary), a
generic explorer for additional corpus-level reports, tests for pipeline.py,
judge-facing docs, and the optional LLM layer.

The module/folder split for that future work is intentionally NOT decided
here. Propose it when that work actually starts, the same way the current
flat layout was proposed (not imposed) for the MVP.

## Why flat layout

`pyproject.toml` sets `[tool.uv] package = false`, so uv does not install the
project as an editable package. With a flat layout, `streamlit run streamlit_app.py`
adds the repo root to `sys.path` automatically, making `import fortriage` work
without sys.path hacks. Verified working in practice, not just in theory.

## Entry point

`streamlit_app.py` is a thin runner (one import + one call). All logic lives
inside the `fortriage/` package.

## pipeline.py as the only path to Forti4D — hard rule

`app.py` (or any other module) must **never** call `subprocess` or import it
directly. All pipeline execution goes through the single public function:

```python
def run_pipeline(source_dir: Path) -> PipelineResult: ...
```

The rest of the application depends **only** on this signature and the
`PipelineResult` dataclass. This is what allows the current local-subprocess
implementation to be swapped for an AWS Lambda invocation later without
touching `app.py` or any other module.

## config.py as single source of truth

All constants related to the pipeline invocation (command name, flags, expected
output filenames, upload constraints) live in `config.py`. No magic strings
scattered across modules.

## File/module naming

All Python files and modules use snake_case (`pipeline.py`, `app.py`,
`config.py`) — no exceptions. (Class-level naming conventions live in
standards.md.)
