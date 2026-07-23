---
inclusion: always
---

# ForTriage — Technical Decisions & Constraints

## Language & runtime

- Python **>=3.10** (the project's own floor; the forti4d dependency itself
  only requires >=3.8, no conflict).

## Key libraries

- **Streamlit** — the dashboard framework.
- **pandas** — CSV parsing and in-memory data handling.
- **Charting library not chosen yet** — no chart has been needed so far (current
  MVP is a raw table). Decide when the curated tier-card/chart views get built
  (see product.md "Not yet built"), in the context of what's actually being
  visualized — not before.

## Common commands

- `uv sync` — install/update dependencies, create `.venv`
- `uv run streamlit run streamlit_app.py` — run the app locally
- `uv run ruff check` / `uv run ruff format` — lint / format
- `uv add <package>` — add a new dependency (never bare `pip install`)

## Package management

- **uv** is the sole package manager. Never use `pip install` or `pip freeze`.
- Dependencies are declared in `pyproject.toml`; lock file is `uv.lock`.
- `[tool.uv] package = false` — the project is not installed as an editable
  package. Imports resolve via cwd on sys.path (standard Python behavior).

## Forti4D as external dependency

- Pinned: `forti4d @ git+https://github.com/acdeveloper-sci/forti4d.git@v0.7.1`
- **Never modify** forti4d source, not even files under `.venv/Lib/site-packages/`.
- All fixes or workarounds must live in our invocation code (`pipeline.py`).

## Pipeline invocation pattern

Forti4D exposes only a CLI (`forti4d.pipeline:main` parses `sys.argv`); there is
no programmatic API. Integration is via `subprocess.run()`:

```python
subprocess.run(
    ["forti4d", "--skip", "visual_graph", "--quiet"],
    env={
        **os.environ,
        "FORT_SRC": str(src_path),
        "FORT_OUT": str(out_path),
        "PYTHONIOENCODING": "utf-8",
    },
    capture_output=True,
    text=True,
    check=True,
)
```

Key points:

- **`FORT_SRC` and `FORT_OUT`** are passed as environment variables in the `env`
  dict of `subprocess.run()` — this is a non-negotiable contract of the tool.
- **`PYTHONIOENCODING=utf-8`** is required on Windows because the subprocess pipe
  does not inherit the console's special Unicode handling. Without it, forti4d's
  Unicode characters (✓/✗) trigger `UnicodeEncodeError` under cp1252.
- **Flags**: `--skip visual_graph` (we don't need graph output) and `--quiet`
  (suppress verbose logging).

## Session isolation

Each `run_pipeline()` call creates unique `TemporaryDirectory` instances for both
`FORT_SRC` (copied sources) and `FORT_OUT` (pipeline outputs). Data is read into
memory (DataFrames / strings) **before** the temp dirs are cleaned up. This
guarantees isolation between concurrent sessions in a multi-user deployment.

## Code standards

- **Linter/formatter**: ruff (configured in dev dependencies). All code must pass
  `ruff check` and `ruff format --check` with zero findings.
- **Style**: PEP 8 compliance, PEP 257 docstrings (imperative mood, module-level
  + public functions), type hints where they add clarity. (Naming conventions
  live in standards.md.)
- **No tests yet** — pytest is available in dev deps but test creation is deferred
  to a later explicit phase.
  