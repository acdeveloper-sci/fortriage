---
inclusion: always
---

# ForTriage — Naming Conventions & Architectural Patterns

## 1. Naming conventions (derived from existing code)

### Modules and files

- All Python files: **snake_case** (`pipeline.py`, `config.py`, `app.py`).

### Functions and variables

- Public functions: **snake_case** (`run_pipeline`, `main`).
- Private helpers: **_leading_underscore + snake_case** (`_execute_analysis`,
  `_read_csv`, `_read_text`). Used for module-internal logic that shouldn't be
  imported elsewhere.
- Local variables and parameters: **snake_case** (`source_dir`, `src_path`,
  `out_path`, `upload_path`, `uploaded_files`).

### Classes and dataclasses

- **PascalCase** (`PipelineResult`, `PipelineError`).
- Dataclasses use `@dataclass(frozen=True)` when the instance is a pure
  value object returned from a function (no mutation after creation).

### Module-level constants (`config.py` pattern)

- **UPPER_SNAKE_CASE** for all module-level constants:
  `FORTI4D_COMMAND`, `FORTI4D_FLAGS`, `REPORT_PRIORITIZATION`,
  `REPORT_CONSOLIDATED`, `PROJECT_SUMMARY`, `ALLOWED_EXTENSIONS`,
  `MAX_UPLOAD_SIZE_MB`.
- Each constant has a type annotation and a PEP 257 docstring immediately
  below it explaining its role.
- Constants are grouped by logical section with `# ──` comment banners.

### Package metadata

- `__version__` in `__init__.py` — lowercase dunder, string value following
  semver (`"0.1.0"`).

---

## 2. Architectural pattern: Port/Adapter (simplified)

`pipeline.py` implements a **Port/Adapter** pattern (also called Hexagonal
Architecture boundary):

- **Port**: the public contract is `run_pipeline(source_dir: Path) -> PipelineResult`.
  The rest of the application (`app.py`, future modules) depends *only* on this
  signature and the `PipelineResult` dataclass. They never import `subprocess`,
  never know about `FORT_SRC`/`FORT_OUT`, and never touch temp directories.

- **Adapter** (current): the body of `run_pipeline()` is the *local subprocess
  adapter* — it creates temp dirs, invokes the `forti4d` CLI, reads outputs into
  memory, and returns a `PipelineResult`.

- **Swap path**: to replace the local subprocess with an AWS Lambda call (or any
  other backend), only the body of `run_pipeline()` changes. The port (signature +
  return type) stays identical, so `app.py` and all downstream consumers compile
  and run without modification.

This is intentionally lightweight — no abstract base class, no dependency
injection framework. A single concrete function behind a stable signature is
sufficient at the current scale.

---

## Explicitly deferred (TBD — revisit when the context exists)

- **Error handling and logging patterns in the UI** — TBD, revisit when there is
  a real UI beyond the raw table (curated views, multi-tab layout, user-facing
  error toasts).
- **Performance rules** — TBD, revisit when there is something to optimize
  (larger corpora, concurrent users, chart rendering latency).
