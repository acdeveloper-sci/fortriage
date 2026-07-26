# Design Document: Dashboard Curated Views

## Overview

This feature replaces ForTriage's current single raw-table MVP with four curated
views — **Overview**, **Drill-down**, **Executive Summary**, and **Report
Explorer** — navigable from a persistent sidebar. It is the project's first
Spec-Driven feature: the existing `pipeline.py` port/adapter contract, flat
package layout, and naming conventions (see `structure.md`, `standards.md`)
are treated as fixed constraints, not renegotiated.

The functional core is unchanged: upload → `run_pipeline()` → render. What
changes is (1) `PipelineResult` grows to carry three more report DataFrames
already produced by Forti4D but currently discarded, and (2) `app.py` stops
being the whole UI and becomes a thin router that dispatches to one of four
new view modules based on session state. Charting is done with **Altair**
(newly added dependency — the first chart this project has needed, resolving
the "not chosen yet" note in `tech.md`), rendered as two independent,
uncomposed chart objects per the non-negotiable Streamlit/Altair constraint
below.

All code in this design is Python — the project's established language
(existing `pipeline.py`/`app.py`/`config.py`, `pyproject.toml`, and all
steering docs are Python-only; there is no ambiguity to resolve here).

## Architecture

`structure.md` explicitly defers the module split for curated views to "when
that work actually starts." This design proposes that split now:

```
fortriage/
├── config.py              ← extended: new filenames, colors, upload caps
├── pipeline.py             ← extended: PipelineResult gains 3 fields
├── state.py                ← NEW: session_state keys, init/reset helpers
├── uploads.py              ← NEW: multi-source upload merge/validation
├── app.py                  ← REWRITTEN: router + sidebar nav only
├── views/                  ← NEW package
│   ├── __init__.py
│   ├── overview.py
│   ├── drilldown.py
│   ├── executive_summary.py
│   └── report_explorer.py
└── components/              ← NEW package: reusable render helpers
    ├── __init__.py
    ├── charts.py             (Altair chart builders)
    ├── metric_bar.py          (label + progress bar + value)
    ├── badges.py              (tier / reachability badges, chip lists)
    └── unit_modal.py          (Overview row-click drill-in dialog)
```

Rationale for the split: each view is independently large enough to justify
its own module (consistent with one-concern-per-file already seen in
`pipeline.py`/`app.py`), and the render helpers in `components/` are shared
by at least two views each (e.g. tier badges appear in Overview's table *and*
Drilldown's header *and* the modal), so factoring them out avoids
duplication rather than introducing premature abstraction.

`pipeline.py` keeps its hard-rule role: it is still the *only* module that
knows about `subprocess`, `FORT_SRC`/`FORT_OUT`, and temp directories. Every
new view module depends only on `PipelineResult` (now with 6 DataFrame/str
fields instead of 3) and `config.py` constants — never on `subprocess` or
file paths directly.

```mermaid
graph TD
    subgraph views["fortriage/views/"]
        OV[overview.py]
        DD[drilldown.py]
        ES[executive_summary.py]
        RE[report_explorer.py]
    end
    subgraph components["fortriage/components/"]
        CH[charts.py]
        MB[metric_bar.py]
        BD[badges.py]
        UM[unit_modal.py]
    end
    APP[app.py<br/>router + sidebar nav]
    ST[state.py<br/>session_state keys]
    UP[uploads.py<br/>merge + validate]
    PIPE[pipeline.py<br/>run_pipeline Port]
    CFG[config.py<br/>constants]
    F4D[(forti4d CLI<br/>subprocess)]

    APP --> ST
    APP --> OV
    APP --> DD
    APP --> ES
    APP --> RE

    OV --> UP
    OV --> CH
    OV --> UM
    OV --> BD
    DD --> MB
    DD --> BD
    RE --> BD

    OV -->|run_pipeline source_dir| PIPE
    PIPE --> F4D
    PIPE --> CFG
    OV --> CFG
    DD --> CFG
    ES --> CFG
    RE --> CFG
    UP --> CFG
    CH --> CFG
    BD --> CFG
```

## Sequence Diagrams

### 1. Empty state → results (Overview, first run)

```mermaid
sequenceDiagram
    participant U as User
    participant OV as views/overview.py
    participant UP as uploads.py
    participant P as pipeline.py
    participant F as forti4d (subprocess)

    U->>OV: select files (a) / drop .zip (b) / pick folder (c)
    OV->>UP: merge_upload_sources(direct, zip, folder, excluded)
    UP-->>OV: list[StagedFile] (deduped, validated)
    OV->>OV: render staged-file chips (removable)
    U->>OV: click "Run analysis"
    OV->>OV: state.analysis_in_progress = True
    OV->>OV: rerender; button disabled / shows spinner
    OV->>P: run_pipeline(upload_path)
    P->>F: subprocess.run(["forti4d", ...])
    F-->>P: exit 0 + 6 output files
    P-->>OV: PipelineResult
    OV->>OV: state.pipeline_result = result
    OV->>OV: state.last_run_completed_at = now()
    OV->>OV: state.run_id = generate_run_id()
    OV->>OV: state.analysis_in_progress = False
    OV->>OV: rerender in results state; enable nav
```

### 2. Overview modal → Drill-down handoff (nice-to-have)

```mermaid
sequenceDiagram
    participant U as User
    participant OV as views/overview.py
    participant UM as components/unit_modal.py
    participant ST as state.py
    participant DD as views/drilldown.py

    U->>OV: click table row
    OV->>UM: open_unit_modal(file, unit)
    UM->>UM: render header/grid/footer from report_prioritization.csv row
    U->>UM: click "Open full drill-down ->"
    UM->>ST: state.selected_unit = (file, unit)
    UM->>ST: state.current_view = "drilldown"
    ST-->>DD: rerun dispatches to drilldown.render()
    DD->>DD: selector pre-selects (file, unit)
```

### 3. New Analysis reset

```mermaid
sequenceDiagram
    participant U as User
    participant OV as views/overview.py
    participant ST as state.py

    U->>OV: click "New Analysis" (sidebar)
    OV->>ST: reset_session_state()
    ST->>ST: pipeline_result = None
    ST->>ST: analysis_in_progress = False
    ST->>ST: current_view = "overview"
    ST->>ST: selected_unit = None
    ST->>ST: overview_filters = defaults
    ST->>ST: excluded_filenames = set()
    ST->>ST: report_explorer_tab = default
    ST->>ST: run_id = None
    ST-->>OV: rerun; empty state renders, nav disables
```

## Components and Interfaces

### `app.py` (rewritten — router only)

**Purpose**: Page config, session-state init, sidebar nav (with disabled
gating), dispatch to the active view's `render()`.

```python
def main() -> None:
    st.set_page_config(page_title="ForTriage", layout="wide")
    state.init_session_state()
    _render_sidebar_nav()
    _dispatch_current_view()
```

**Responsibilities**:
- Never renders view content itself — delegates entirely to `views/*.render()`.
- Owns the sidebar: title, nav buttons (`st.button(..., disabled=...)`), and,
  in results state, the last-run summary + "New Analysis" button.
- Nav buttons for Drill-down / Executive Summary / Report Explorer pass
  `disabled=(state.pipeline_result is None)`. Streamlit renders `disabled`
  buttons dimmed with a non-interactive cursor natively, and — critically —
  suppresses the `on_click` callback, so disabled truly means unclickable,
  not just visually muted.
- Also renders an "AI Insights" nav item between Executive Summary and
  Report Explorer, permanently `disabled=True` regardless of
  `pipeline_result` state — it is out of scope for this spec (LLM layer,
  later roadmap phase per `product.md`) and exists in the sidebar only as a
  visible placeholder, with the same dimmed/non-interactive treatment as any
  other disabled item.
- In results state, the "LAST RUN" sidebar block renders three lines: the
  label "LAST RUN", then `"{file_count} files · {unit_count} units"`, then
  the full run timestamp formatted `YYYY-MM-DD HH:MM:SS` — not just a unit
  count and a bare time.

### `views/overview.py`

**Purpose**: Empty-state upload flow *and* results-state summary/charts/table.

**Interface**:
```python
def render() -> None:
    """Dispatch to empty or results sub-view based on state.pipeline_result."""

def _render_empty() -> None: ...
def _render_results(result: PipelineResult) -> None: ...
def _render_summary_cards(prioritization: pd.DataFrame) -> None: ...
def _render_charts(prioritization: pd.DataFrame) -> None: ...
def _render_table(prioritization: pd.DataFrame) -> None: ...
```

**Responsibilities**:
- Empty state: renders the existing multi-file `st.file_uploader` (mechanism
  a — untouched, imported/called as-is from the existing widget code) and a
  `.zip` `st.file_uploader` (mechanism b). A third mechanism (a
  folder-picker custom component) was evaluated and dropped from scope —
  `st.components.v1.html` has no return-value bridge back to Python, and
  the `.zip` mechanism already covers the same use case. Merges the 2
  sources via `uploads.merge_upload_sources()` into a chip list, then the
  "Run analysis" button.
- "Run analysis" button: while `state.analysis_in_progress` is `True`, the
  button is rendered `disabled=True` and the invocation of `run_pipeline`
  is additionally wrapped in `st.spinner("Running analysis...")`, so a
  second click cannot fire a concurrent `run_pipeline` call for the same
  run. `analysis_in_progress` is set `True` immediately on click (before
  `run_pipeline` is invoked) and set back to `False` in every exit path —
  success, `PipelineError`, and `FileNotFoundError` — via a `try/finally`.
- Results state header: title "Overview", subtitle
  `"Prioritized triage across {N} units from {M} source files."` (N/M computed
  from the current `PipelineResult`), and the run identifier
  (`state.run_id`, e.g. `run_0417`) right-aligned opposite the title.
- Results state: 5 tier summary cards — each showing the tier's unit count
  and, below it, its `% of units` share of the corpus — the two independent
  Altair charts (always full-corpus, unfiltered — see Data Flow) titled
  "Distribution by tier" and "Complexity vs. coupling" (the latter with the
  small caption "bubble size = Pct_Legacy"), and the filterable table with
  the three combinable filters.
- Row-click (nice-to-have): wires `st.dataframe(..., on_select="rerun",
  selection_mode="single-row")` to `components.unit_modal.open_unit_modal()`.

### `views/drilldown.py`

**Purpose**: Single-unit detail from `report_consolidated.csv`, cross-referenced
with tier/score from `report_prioritization.csv`.

**Interface**:
```python
def render() -> None: ...
def _build_unit_options(consolidated: pd.DataFrame) -> dict[str, tuple[str, str]]:
    """Return {"unit_name (file.ext)": (file, unit)} for the selectbox."""

def _lookup_tier_and_score(
    prioritization: pd.DataFrame, file: str, unit: str
) -> tuple[str, float] | None:
    """Cross-reference by the (File, Unit) composite key. See Correctness
    Properties — Unit names are NOT unique across files in the corpus."""
```

**Responsibilities**:
- Renders the searchable unit selector (native `st.selectbox` type-ahead +
  scroll already satisfies "searchable/filterable... with scroll").
- Pre-selects `state.selected_unit` when set (modal handoff), otherwise
  defaults to the first unit alphabetically.
- Renders header (unit/file/type + tier badge + score) using the
  cross-referenced values, never values invented locally.
- Renders Complexity, Coupling, Density sections as `metric_bar` rows, and
  Reachability as the mixed badge/chip/bar section described in Data Models.
- Never renders `Clone_Status` or `Strategy` (those belong only to the
  Overview modal).

### `views/executive_summary.py`

**Purpose**: Render the real `PROJECT_SUMMARY.md` content, section 1 as KPI
cards, sections 2+ as literal markdown.

**Interface**:
```python
def render() -> None: ...
def _split_markdown_sections(markdown_text: str) -> dict[int, str]:
    """Split on '## N. Title' headings. Keys are whatever numbers are
    actually present in the file (e.g. {1,2,3,4,6,7}) — never renumbered,
    never gap-filled."""

def _parse_global_metrics(section_1_text: str) -> dict[str, str]:
    """Extract '- **Label**: Value' bullet pairs from section 1 only."""
```

**Responsibilities**:
- Title + subtitle `"PROJECT_SUMMARY.md — Forti4D static analysis report"`.
- Section 1 rendered as `st.columns` of KPI cards from the parsed dict.
- Every other key in the split dict (in ascending order, whatever is
  present) rendered via `st.markdown(section_text)` verbatim — heading
  number, description prose, and table exactly as authored by Forti4D.

### `views/report_explorer.py`

**Purpose**: Tab-switch between the 3 additional reports, each as a plain table.

**Interface**:
```python
def render() -> None: ...
```

**Responsibilities**:
- Subtitle `"Additional reports produced by the analysis run."`.
- `st.segmented_control` with 3 options (Migration Strategy / Common
  Coupling / Clones) — the same widget used for Overview's quick tier
  filter, which is exactly what gives both the "active = accent, inactive =
  outline" look for free, with zero custom CSS, and guarantees the two are
  visually identical by construction rather than by convention.
- Renders the selected DataFrame with `st.dataframe`, using only the
  verified real columns for that file (see Data Models) — no derived or
  invented columns.

### `state.py` (new)

**Interface**:
```python
def init_session_state() -> None:
    """Set every key to its default IF NOT already present. Idempotent —
    safe to call on every rerun."""

def reset_session_state() -> None:
    """Reset every key to its default. Used by 'New Analysis'."""
```

**Session keys**:

| Key | Type | Default | Set by | Read by |
|---|---|---|---|---|
| `pipeline_result` | `PipelineResult \| None` | `None` | Overview (run analysis) | `app.py` nav gating, all views |
| `analysis_in_progress` | `bool` | `False` | Overview (run analysis start/finish) | Overview "Run analysis" button state |
| `current_view` | `str` | `"overview"` | `app.py` nav, unit modal | `app.py` dispatch |
| `selected_unit` | `tuple[str, str] \| None` | `None` | unit modal handoff | Drilldown selector |
| `overview_filters` | `dict` | `{"search": "", "type": "ALL", "tier": "ALL"}` | Overview filter widgets | Overview table |
| `excluded_filenames` | `set[str]` | `set()` | zip-sourced staged-file chip "×" | `uploads.merge_upload_sources` |
| `report_explorer_tab` | `str` | `"migration_strategy"` | Report Explorer segmented control | Report Explorer |
| `last_run_completed_at` | `datetime \| None` | `None` | Overview (run analysis) | `app.py` sidebar last-run info |
| `run_id` | `str \| None` | `None` | Overview (run analysis) | Overview results header |
| `modal_unit` | `tuple[str, str] \| None` | `None` | table row selection | `unit_modal.py` |
| `overview_table_reset_token` | `int` | `0` | `unit_modal.py` "Close" button | Overview table `key=` (forces a fresh, selection-less table widget on close, since `st.dataframe` row selection otherwise persists across reruns) |
| `uploader_reset_token` | `int` | `0` | Overview "Limpiar todo" button | Both Overview `file_uploader` `key=`s (forces fresh, empty uploader widgets on an explicit full reset, since neither uploader supports removing a single file from its own state) |
| `last_zip_identity` | `tuple[str, int] \| None` | `None` | Overview (per render, via `uploads.compute_zip_identity`) | Overview (detects the uploaded zip changing — removed, replaced, or re-uploaded — to clear `excluded_filenames`, which is now dedicated solely to zip-sourced chips) |

`current_view` is the single router key: `app.py` reads it once per rerun to
decide which `views/*.render()` to call. Because Streamlit persists
`session_state` for the lifetime of a browser session (not across sessions —
matching the existing "never persists between sessions" product boundary),
this satisfies "last-run persistence within a session" with no extra
storage layer.

### `uploads.py` (new)

**Interface**:
```python
@dataclass(frozen=True)
class StagedFile:
    """Duck-type compatible with Streamlit's UploadedFile (.name, .getbuffer())
    so _execute_analysis() can treat both upload mechanisms uniformly."""
    name: str
    data: bytes

    def getbuffer(self) -> bytes:
        return self.data


def extract_zip_entries(zip_file) -> list[StagedFile]:
    """Read a .zip UploadedFile, keep only ALLOWED_EXTENSIONS entries,
    flatten paths to basenames (zip-slip mitigation), enforce
    MAX_FILE_SIZE_MB per entry."""

def merge_upload_sources(
    direct_files: list,
    zip_file,
    excluded_filenames: set[str],
) -> list[StagedFile]:
    """Merge the 2 sources by filename. Direct files win over zip entries
    sharing the same name. `excluded_filenames` — populated only by
    zip-sourced chips' "×", per the UX plan that direct-mechanism chips
    have no removal control of their own — is removed from the result
    regardless of source."""
```

> **`components/folder_picker.py` — evaluated, dropped from scope.** A third
> upload mechanism (full folder selection, wrapping a native
> `<input type="file" webkitdirectory multiple>` inside
> `st.components.v1.html`) was designed and implemented earlier in this
> spec, then removed: `st.components.v1.html` has no return-value bridge
> back to Python — that requires `st.components.v1.declare_component` with
> a compiled JS/TS frontend build, which was judged not worth the added
> toolchain for this project. The `.zip` mechanism already covers the same
> "upload a whole folder" use case without that limitation.

### `components/charts.py` (new)

```python
def tier_distribution_chart(prioritization: pd.DataFrame) -> alt.Chart: ...
def cc_fanin_scatter_chart(prioritization: pd.DataFrame) -> alt.Chart: ...
```

Both return a fully independent `alt.Chart` — never composed via
`hconcat`/`vconcat`/`layer`/shared `on_select`, per the non-negotiable
Streamlit/Altair constraint. Each is rendered with its own
`st.altair_chart(chart, use_container_width=True)` call.

### `components/metric_bar.py` (new)

```python
def render_metric_bar(label: str, value: float, max_value: float, unit: str = "") -> None:
    """Render `label` + a horizontal proportional bar + the raw value.
    Precondition: max_value >= 0. If max_value == 0, renders a 0%-filled
    bar (never divides by zero)."""
```

`max_value` per metric is the maximum of that column across the **entire**
consolidated corpus for the current run, computed once per render of
Drilldown — so a unit's bar length is proportional to the worst case
actually observed in this analysis, not an arbitrary fixed scale.

### `components/badges.py` (new)

```python
def render_tier_badge(tier: str) -> None: ...          # TIER_COLORS
def render_reachability_badge(status: str) -> None: ... # REACHABILITY_COLORS
def render_chip_list(items: list[str]) -> None: ...      # e.g. Via_Entry_Points
```

### `components/unit_modal.py` (new — nice-to-have, cut cleanly if time-constrained)

```python
@st.dialog("Unit detail")
def open_unit_modal(file: str, unit: str) -> None:
    """Read the single matching row from report_prioritization.csv by the
    (File, Unit) key. Render header (unit/file/tier badge), 2x3 metric grid
    (Score/CC, Fan_In/Pct_Legacy, Reachability_Status/Clone_Status), final
    full-width Strategy row, and footer (Close / Open full drill-down ->)."""
```

Cutting this component requires no changes elsewhere: Overview's table
still renders and filters normally without row-click wired up, and
Drilldown's unit pre-selection via `state.selected_unit` simply never gets
populated by this path (it stays `None`, the documented default).

## Data Models

### Cross-reference key

```python
UnitKey = tuple[str, str]  # (File, Unit) — NOT Unit alone.
```

`Unit` names repeat across files in the sample corpus (e.g. `calc_growth`,
`calc_metrics`, `compute_load`, `math_util_a`, `math_util_b` all appear in
both `utils.f90` and `utils_copy.f90`). Every cross-file lookup in this
design — Drilldown's tier/score header, the Overview modal, the modal→
Drilldown handoff — uses the `(File, Unit)` tuple, never `Unit` in
isolation.

### `report_prioritization.csv` → Overview table + modal, Drilldown header lookup

Verified columns (17 total): `Priority, Score, File, Unit, Type, CC, Fan_In,
Pct_Legacy, Reachability_Status, Clone_Status, Strategy, Implicit_None,
Has_Equiv, Score_CC, Score_FanIn, Score_Legacy, Score_Clon, Score_E4`.

Columns actually **rendered**:
- Overview table: `Priority, Score, File, Unit, Type, CC, Fan_In,
  Pct_Legacy, Reachability_Status, Clone_Status, Strategy`.
- Overview modal: `Unit, File, Type` (header) + `Score, CC, Fan_In,
  Pct_Legacy, Reachability_Status, Clone_Status, Strategy` (grid).
- Drilldown header (lookup only, not the table): `Priority` (as tier),
  `Score`.

`Reachability_Status ∈ {REACHABLE, UNREACHABLE, ENTRY_POINT}` per the
verified sample. `Clone_Status` is blank for most rows and one of
`{DIVERGED, SIMILAR, IDENTICAL}` when populated — confirmed as a closed
enum by `.docs/forti4d-reference/forti4d/doc/scripts/prioritization.md`
("Worst clone state for this unit: DIVERGED, SIMILAR, IDENTICAL, or
blank"), not merely inferred from the sample. Any other string (e.g. a
`CLONE_OF:...`-style value seen in one UI mockup) is not a real value this
column can take and must not be rendered by the badge component.

### `report_consolidated.csv` → Drilldown body

Verified columns used (of 34 total in the real file, per
`.docs/forti4d-reference/forti4d/doc/scripts/consolidate.md` — the official
column count; the earlier "32" figure was a manual miscount against the
sample and is corrected here):

| Section | Label shown | Column | Presentation |
|---|---|---|---|
| Complexity | Cyclomatic Complexity | `CC` | bar |
| Complexity | Lines of code | `LOC` | bar |
| Complexity | Net lines of code | `SLOC_net` | bar |
| Coupling | Fan-In | `Fan_In` | bar |
| Coupling | Fan-Out | `Fan_Out` | bar |
| Coupling | Common coupling vars | `N_Common_Blocks` | bar |
| Density | Comment ratio % | `Pct_Comment` | bar |
| Density | Complexity density (CC/SLOC) | `CC_SLOC` | bar |
| Reachability | Status | `Status` | badge (`REACHABLE`/`UNREACHABLE`/`ENTRY_POINT`) |
| Reachability | Reachable via | `Via_Entry_Points` | chip list (text, semicolon-separated; empty ⇒ render "—") |
| Reachability | Pct_Legacy | `Pct_Legacy` | bar (0–100%) |

Note the deliberate naming divergence already resolved with the user:
`Status` here (not `Reachability_Status` — that name only exists in
`report_prioritization.csv`). Header (`File, Unit, Type`) also comes from
this file; tier + score for the header come from the prioritization
cross-reference above, **not** from any column in this file (no such
columns exist here).

`Clone_Status` and `Strategy` are explicitly never rendered in Drilldown.

### `PROJECT_SUMMARY.md` → Executive Summary

Real section numbers present: `1, 2, 3, 4, 6, 7` (no `5` — never
synthesized). Section 1 parsed into 4 KPI values (`Total Files`, `Total
Lines of Code (LOC)`, `Total Program Units`, `Average LOC per file`).
Sections `2, 3, 4, 6, 7` rendered as literal markdown blocks including their
tables.

### `report_migration_strategy.csv` → Report Explorer, tab 1

Verified columns (14): `Priority_Num, Strategy, File, Unit, Type, ICM, IVC,
Pct_Calc, Pct_Control, Pct_Legacy, Fan_In, Fan_Out, Reachability_Status,
Explanation`. This is a **one-row-per-unit** report (26 records in the
verified sample, including `File` and `Unit` columns), sorted by
`Priority_Num` — it is **not** pre-aggregated by strategy. Rows sharing the
same `Priority_Num`/`Strategy` appear grouped visually only because of that
sort order, not because of any grouping/aggregation step. Rendered as-is,
in file order, no re-grouping.

### `common_coupling.csv` → Report Explorer, tab 2

**Real filename has no `report_` prefix** — used verbatim everywhere
(constant name, on-disk lookup, UI label if ever shown). Verified columns
(6): `Block, N_Units, N_Files, Risk, Units, Files`.

### `report_clones.csv` → Report Explorer, tab 3

Verified columns (8): `Unit, Type, File_A, File_B, SLOC_A, SLOC_B,
Similarity_Pct, Status`. `Status ∈ {DIVERGED, SIMILAR, IDENTICAL}` per the
verified sample.

## Data Flow

| View | Source(s) | Confirmed columns used |
|---|---|---|
| Overview (empty) | none (upload widgets only) | n/a |
| Overview (results) — cards, charts | `report_prioritization.csv` | `Priority, Score, CC, Fan_In, Pct_Legacy` (charts always render the **full**, unfiltered corpus — see below) |
| Overview (results) — table | `report_prioritization.csv` | all 11 rendered columns listed above |
| Overview — modal | `report_prioritization.csv` | same row as the table, by `(File, Unit)` |
| Drill-down | `report_consolidated.csv` (body) + `report_prioritization.csv` (header tier/score, lookup only) | listed in Data Models table above |
| Executive Summary | `PROJECT_SUMMARY.md` | sections 1 (parsed to KPIs), 2/3/4/6/7 (literal markdown) |
| Report Explorer | `report_migration_strategy.csv` / `common_coupling.csv` / `report_clones.csv` (one at a time, by tab) | full verified column list per file, no additions |

**Design decision — filters affect the table only, not the charts.** The
spec places "filterable/sortable table" and its 3 filter mechanisms
explicitly under "Below:" the charts, describing a self-contained table
section. Charts show the analysis's full tier/CC/Fan-In/Pct_Legacy picture
at all times; only the table narrows. This is called out here because it is
a real design choice, not an oversight — and it is covered by a formal
correctness property below so it can't silently regress into "charts follow
filters" behavior later.

## Session State Management

Covered structurally in `state.py` above. Summary of the four behaviors
called out in scope:

1. **Navigation between views** — single `current_view` key, set by sidebar
   nav buttons (`app.py`) or by the modal's "Open full drill-down ->"
   button; read once per rerun by `app.py`'s dispatcher.
2. **Cross-view unit selection** — `selected_unit`, a `(File, Unit)` tuple,
   set only by the modal handoff, consumed once by Drilldown's selector
   default, never mutated by Drilldown itself (the user can still pick a
   different unit afterwards — that's a normal selectbox interaction, not a
   state key change).
3. **Last-run persistence within a session** — `pipeline_result` and
   `last_run_completed_at` live in `st.session_state`, which Streamlit
   preserves across reruns for the lifetime of the browser session (not
   across sessions — that boundary from `product.md` is unaffected).
4. **New-analysis reset** — `reset_session_state()` sets every key back to
   its table default in one call, invoked only by the sidebar "New
   Analysis" button.

## Algorithmic Pseudocode / Key Functions with Formal Specifications

### `uploads.merge_upload_sources()`

```python
def merge_upload_sources(
    direct_files: list,
    zip_file,
    excluded_filenames: set[str],
) -> list[StagedFile]:
    staged: dict[str, StagedFile] = {}

    for uf in direct_files or []:
        if uf.name not in staged:
            staged[uf.name] = StagedFile(uf.name, uf.getbuffer())

    if zip_file is not None:
        for sf in extract_zip_entries(zip_file):
            if sf.name not in staged:
                staged[sf.name] = sf

    return [sf for name, sf in staged.items() if name not in excluded_filenames]
```

**Preconditions:**
- `direct_files` is whatever `st.file_uploader(accept_multiple_files=True)`
  returns (`list[UploadedFile]` or `None`).

**Postconditions:**
- No two entries in the returned list share a `name` (first-registered
  mechanism wins: direct files, then zip).
- Every `name` in `excluded_filenames` is absent from the result, regardless
  of which mechanism it came from. In practice this set is populated only
  by zip-sourced chips' "×" — direct-mechanism chips have no removal
  control of their own (see the UX plan in `views/overview.py`).
- Order of mechanisms checked (direct → zip) is the *only* tie-break rule;
  nothing else determines which duplicate survives.

**Loop invariants:** at the start of each loop iteration, `staged` contains
no duplicate keys (trivially true since it's a `dict`) and every value
already inserted came from a strictly earlier-checked mechanism than the
one currently being iterated.

### `drilldown._lookup_tier_and_score()`

```python
def _lookup_tier_and_score(
    prioritization: pd.DataFrame, file: str, unit: str
) -> tuple[str, float] | None:
    match = prioritization[
        (prioritization["File"] == file) & (prioritization["Unit"] == unit)
    ]
    if match.empty:
        return None
    row = match.iloc[0]
    return (row["Priority"], float(row["Score"]))
```

**Preconditions:**
- `file`/`unit` come from the same consolidated row currently displayed
  (never user-typed free text).

**Postconditions:**
- Returns `None` only if the `(file, unit)` pair genuinely has no matching
  row in `report_prioritization.csv` (should not happen for a well-formed
  pipeline run, but the header must degrade gracefully — e.g. show "—"
  instead of a crash — rather than assume a match always exists).
- If a match exists, the returned `Priority`/`Score` are from the **same**
  row identified by the full `(File, Unit)` pair — never a partial match on
  `Unit` alone (see Correctness Properties).

**Loop invariants:** N/A (vectorized boolean-mask lookup, no explicit loop).

### `executive_summary._split_markdown_sections()`

```python
_SECTION_RE = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)

def _split_markdown_sections(markdown_text: str) -> dict[int, str]:
    matches = list(_SECTION_RE.finditer(markdown_text))
    sections: dict[int, str] = {}
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown_text)
        sections[int(m.group(1))] = markdown_text[start:end].rstrip()
    return sections
```

**Preconditions:**
- `markdown_text` is `PipelineResult.project_summary` as read verbatim from
  `PROJECT_SUMMARY.md` — never pre-processed or renumbered before this call.

**Postconditions:**
- The returned dict's key set is exactly whichever `## N.` headings are
  physically present in the source text — e.g. `{1,2,3,4,6,7}` for the
  verified sample, `5` genuinely absent, never backfilled or renumbered to
  close the gap.
- Each value is the full text of that section (heading + body) up to but
  not including the next heading, byte-for-byte from the source.

**Loop invariants:** each iteration only ever consumes text strictly between
two consecutive heading matches (or the last heading and end-of-string);
sections never overlap and never drop trailing content.

## Chart Specifications (Altair)

Both charts are **independent** `alt.Chart` objects. Per the non-negotiable
constraint, neither is combined with the other via `hconcat`/`vconcat`/
`layer`, and neither uses `on_select` linked to the other. Each is rendered
with its own `st.altair_chart(..., use_container_width=True)` call and
relies solely on Altair's own per-chart tooltip/zoom interactivity.

### Tier distribution chart

```python
def tier_distribution_chart(prioritization: pd.DataFrame) -> alt.Chart:
    counts = (
        prioritization["Priority"]
        .value_counts()
        .reindex(TIER_ORDER, fill_value=0)
        .rename_axis("tier")
        .reset_index(name="count")
    )
    return (
        alt.Chart(counts)
        .mark_arc(innerRadius=60)
        .encode(
            theta=alt.Theta("count:Q", title="Units"),
            color=alt.Color(
                "tier:N",
                sort=TIER_ORDER,
                scale=alt.Scale(domain=TIER_ORDER, range=[TIER_COLORS[t] for t in TIER_ORDER]),
                legend=alt.Legend(title=None),
            ),
            tooltip=["tier:N", "count:Q"],
        )
        .properties(height=300)
    )
```

Chosen as a **donut** chart (`mark_arc` with `innerRadius`), matching the
reference mockups — the spec allowed either donut or bar, and the mockups
consistently show a donut with a side legend listing each tier's count. A
bar alternative (`mark_bar()` with an `x`/`y` encoding on `tier:N`/`count:Q`
and the same color scale) remains a drop-in swap if preferred later — same
data shape, same color scale.

### CC vs Fan-In scatter chart

```python
def cc_fanin_scatter_chart(prioritization: pd.DataFrame) -> alt.Chart:
    return (
        alt.Chart(prioritization)
        .mark_circle(opacity=0.7)
        .encode(
            x=alt.X("CC:Q", title="Cyclomatic Complexity"),
            y=alt.Y("Fan_In:Q", title="Fan-In"),
            color=alt.Color(
                "Priority:N",
                scale=alt.Scale(domain=TIER_ORDER, range=[TIER_COLORS[t] for t in TIER_ORDER]),
                legend=alt.Legend(title="Tier"),
            ),
            size=alt.Size("Pct_Legacy:Q", title="% Legacy", scale=alt.Scale(range=[20, 500])),
            tooltip=["Unit", "File", "Priority", "Score", "CC", "Fan_In", "Pct_Legacy"],
        )
        .properties(height=400)
        .interactive()
    )
```

`.interactive()` enables the chart's own pan/zoom; combined with Altair's
default tooltip rendering, this satisfies "native interactivity... is
sufficient on its own" without any cross-chart wiring.

## Example Usage

```python
# app.py
def main() -> None:
    st.set_page_config(page_title="ForTriage", layout="wide")
    state.init_session_state()
    _render_sidebar_nav()
    view = state.get_current_view()
    if view == "overview":
        overview.render()
    elif view == "drilldown":
        drilldown.render()
    elif view == "executive_summary":
        executive_summary.render()
    elif view == "report_explorer":
        report_explorer.render()


def _render_sidebar_nav() -> None:
    has_results = st.session_state["pipeline_result"] is not None
    st.sidebar.title("ForTriage")
    st.sidebar.caption("FORTRAN LEGACY TRIAGE")
    if st.sidebar.button("Overview"):
        st.session_state["current_view"] = "overview"
    if st.sidebar.button("Drill-down", disabled=not has_results):
        st.session_state["current_view"] = "drilldown"
    if st.sidebar.button("Executive Summary", disabled=not has_results):
        st.session_state["current_view"] = "executive_summary"
    # Out of scope for this spec — always disabled, visible placeholder only.
    st.sidebar.button("AI Insights", disabled=True)
    if st.sidebar.button("Report Explorer", disabled=not has_results):
        st.session_state["current_view"] = "report_explorer"

    if has_results:
        result = st.session_state["pipeline_result"]
        file_count = result.prioritization["File"].nunique()
        unit_count = len(result.consolidated)
        st.sidebar.caption("LAST RUN")
        st.sidebar.caption(f"{file_count} files · {unit_count} units")
        st.sidebar.caption(
            f"{st.session_state['last_run_completed_at']:%Y-%m-%d %H:%M:%S}"
        )
        if st.sidebar.button("New Analysis"):
            state.reset_session_state()
```

## Correctness Properties

### Property 1: Filter combination narrows, never replaces

For any Overview table filter state `(search, type, tier)`, the visible row
set equals the intersection of the three individual predicates:
`visible = corpus.filter(matches_search) ∩ corpus.filter(matches_type) ∩
corpus.filter(matches_tier)`. Relaxing any one filter back to its default
(`""`, `"ALL"`, `"ALL"`) can only add rows back, never remove additional
rows. The "Showing X of Y" indicator always reports `len(visible)` and
`len(corpus)` for the *current* run — never a stale count from a previous
run or from before a filter changed.

**Validates: Requirements 6.2, 6.3, 6.4**

### Property 2: Tier/score cross-reference is keyed by (File, Unit), never Unit alone

For every unit whose tier/score is displayed outside
`report_prioritization.csv` itself (Drilldown header, modal-to-Drilldown
handoff), the displayed `Priority`/`Score` are the values from the
`report_prioritization.csv` row matching **both** `File` and `Unit` of the
unit currently shown — not a row that merely matches `Unit`. This matters
concretely: `calc_growth` exists in both `utils.f90` and `utils_copy.f90`
with different scores in the sample data, so a `Unit`-only lookup would be
observably wrong for this exact corpus.

**Validates: Requirements 8.3, 13.2**

### Property 3: Disabled navigation truly blocks access, not just visually

While `pipeline_result is None`, (a) the Drill-down / Executive Summary /
Report Explorer sidebar buttons are rendered with `disabled=True` and
therefore cannot invoke their `on_click`/click-handling code path at all
(Streamlit's own guarantee for disabled widgets), and (b) even if
`current_view` were somehow set to one of those views while
`pipeline_result` is `None` (e.g. leftover state), each view's `render()`
independently checks for `None` and renders a "run an analysis first"
fallback instead of its real content. Both guards must hold — the disabled
button alone is a UI-level guarantee; the render-time check is the
data-level guarantee.

**Validates: Requirements 1.2, 1.4, 1.6**

### Property 4: Rendered columns match the verified real structure exactly

For each of the six report sources, the set of columns ever passed to a
Streamlit render call (`st.dataframe`, `st.metric`, `metric_bar`, badges,
chip lists) is a subset of that file's verified column list in Data Models.
No view renders a column name that does not appear in the corresponding
verified list — in particular, Drilldown never renders `Clone_Status`,
`Strategy`, `"Executable statements"`, or `"Statement density"` (none of
which exist as real columns/labels), and Report Explorer never renders
invented columns for `common_coupling.csv` or `report_clones.csv` beyond
their verified 6 and 8 columns respectively.

**Validates: Requirements 13.1, 6.5, 8.7, 11.4**

### Property 5: New Analysis reset is complete

After `reset_session_state()` runs, every key in the Session State table is
back to its listed default simultaneously — not a partial reset (e.g.
clearing `pipeline_result` but leaving `overview_filters` stale would let a
second run silently start pre-filtered, or leaving a stale `run_id` would
mislabel the next run's results header). Immediately after reset, Overview
renders its empty state and all three other nav buttons are disabled again
(AI Insights remains disabled regardless, per its permanent out-of-scope
placeholder status).

**Validates: Requirements 2.3, 2.4, 12.2**

### Property 6: Modal to Drill-down handoff selects the intended unit

If the modal's "Open full drill-down ->" is clicked for unit `(f, u)`, then
on the very next render of Drilldown, the unit selector's pre-selected
value corresponds exactly to `(f, u)` — not to the alphabetically-first
unit, and not to whatever was previously selected in a prior Drilldown
visit in the same session.

**Validates: Requirements 7.3, 7.4**

### Property 7: Executive Summary never renumbers or fills gaps

The set of section numbers rendered by Executive Summary is exactly the set
of `## N.` headings physically present in `PROJECT_SUMMARY.md` for the
current run. If section `5` is absent from the source (as in the verified
sample), it is absent from the rendered page too — never synthesized as an
empty section, never causing `4` and `6` to be renumbered to `4` and `5`.

**Validates: Requirements 10.1, 10.4**

### Property 8: Charts always reflect the full corpus, independent of table filters

Changing any of the 3 table filters never changes the data backing either
Altair chart. Both charts are computed from the unfiltered
`report_prioritization.csv` for the current run, every time.

**Validates: Requirements 5.4**

### Property 9: Run analysis cannot be invoked concurrently for the same run

While `state.analysis_in_progress` is `True`, the "Run analysis" button is
rendered `disabled=True` and therefore cannot invoke a second `run_pipeline`
call through its own click handler (the same Streamlit disabled-widget
guarantee as Property 3). `analysis_in_progress` transitions `True -> False`
exactly once per click, on every exit path of the run (success,
`PipelineError`, `FileNotFoundError`) — never left `True` after the
Overview_View has finished handling that invocation.

**Validates: Requirements 4.4, 4.6, 4.7, 4.8**

## Error Handling

| Scenario | Response | Recovery |
|---|---|---|
| Zip entry fails extension allowlist | Silently skipped from the merge (not an error dialog per-file — a hackathon-scale corpus doesn't need per-file toasts) | User can still run analysis with whatever valid entries remain |
| Zip entry exceeds `MAX_FILE_SIZE_MB` | Skipped; a single aggregate `st.warning` lists skipped filenames after merge | User can remove the oversized source and re-zip, or proceed without it |
| Zip entry path contains `..` or is absolute (zip-slip) | Skipped and flattened to basename; never written outside the temp upload dir | N/A — mitigated by construction, not surfaced as a user-facing error |
| Folder picker returns a file over `MAX_FILE_SIZE_MB` | Same as zip: skipped, aggregate warning | Same |
| `run_pipeline()` raises `PipelineError` | `st.error` with the forti4d stderr tail (existing `app.py` pattern, unchanged); `analysis_in_progress` is reset to `False` via `try/finally` | User can adjust sources and re-run without leaving Overview; "Run analysis" is re-enabled |
| `run_pipeline()` raises `FileNotFoundError` for a new report (migration strategy / common coupling / clones) | `st.error` naming the missing file; `pipeline_result` is not set (all-or-nothing — a partial result is never stored); `analysis_in_progress` is reset to `False` via `try/finally` | Re-run once the underlying issue (e.g. forti4d version mismatch) is resolved; "Run analysis" is re-enabled |
| Drilldown lookup finds no `(File, Unit)` match in `report_prioritization.csv` | Header shows "—" for tier/score instead of raising | Rest of Drilldown (body sections) still renders normally |
| `PROJECT_SUMMARY.md` missing a KPI bullet in section 1 | That KPI card shows "—" instead of a `KeyError` | Other KPI cards still render |

## Testing Strategy

Per `tech.md`, no test suite exists yet ("deferred to a later explicit
phase") — this section describes the intended approach for when that phase
starts, not tests delivered by this design.

**Unit tests** (pytest, already a dev dependency): `uploads.merge_upload_sources`
dedup/exclusion behavior, `drilldown._lookup_tier_and_score` composite-key
matching (including the `calc_growth` cross-file collision case from the
real sample), `executive_summary._split_markdown_sections` against the real
`PROJECT_SUMMARY.md` fixture, `metric_bar.render_metric_bar`'s
zero-max-value edge case, and `overview_view`'s "Run analysis" handler
verifying `analysis_in_progress` is `True` for the duration of the
`run_pipeline` call and `False` again on every exit path (success,
`PipelineError`, `FileNotFoundError`).

**Property-based tests**: `hypothesis` (would be added via `uv add --group
dev hypothesis`) for CP1 (filter intersection monotonicity — generate random
`(search, type, tier)` triples over a fixed corpus fixture and assert the
subset relationship) and CP2 (generate corpora with intentionally colliding
`Unit` names across distinct `File`s and assert the lookup never returns the
wrong file's row).

**Manual/visual verification**: final pixel-level spacing, card layout, and
color choices should be checked against the mockups in `.docs/ui_mockups/`
during implementation — this design's layout descriptions are derived from
the textual spec plus the mockup cross-check already performed (see "Note
on visual reference" below), but the mockups remain the right tool for
final visual polish passes not otherwise captured in writing here.

## Performance Considerations

Sample corpus scale (~8 files, ~26 units) makes this a non-issue at
present, consistent with `standards.md` deferring performance rules until
"there is something to optimize." Two forward-looking notes worth recording
now rather than rediscovering later:
- Chart builder functions (`components/charts.py`) are pure functions of a
  DataFrame — if corpora grow large enough for chart construction to be
  noticeable, they are natural `st.cache_data` candidates without any
  further refactor.
- `metric_bar`'s per-render "max across the corpus" computation
  (`consolidated[column].max()`) is O(units) per metric per Drilldown
  render — trivial at this scale, worth a single `st.cache_data` wrap if
  corpora grow to thousands of units.

## Security Considerations

- **Zip-slip mitigation**: every extracted zip entry is written using only
  its basename (`Path(entry.filename).name`), never the raw archive path —
  entries containing `..` or absolute paths cannot escape the temp upload
  directory.
- **Uniform size cap across mechanisms**: `MAX_FILE_SIZE_MB` is enforced in
  Python for zip and folder sources, because the folder-picker path
  bypasses Streamlit's native `server.maxUploadSize` cap that already
  protects the two `st.file_uploader`-based mechanisms.
- **Extension allowlist enforced twice for zip/folder**: once implicitly by
  what the browser lets the user pick (folder picker has no filter, so this
  is client-side-only and not trusted), and again authoritatively in Python
  against `ALLOWED_EXTENSIONS` before anything is written to disk or handed
  to `run_pipeline()`.
- **No new persistence**: all three mechanisms still funnel into the exact
  same ephemeral `tempfile.TemporaryDirectory` flow `app.py` already uses —
  the "never persists between sessions" product boundary is unaffected by
  adding two more input mechanisms.
- **forti4d itself remains untouched**: none of this feature's code paths
  add, remove, or patch anything under `.venv/`; all new logic lives in
  `fortriage/` per the existing hard rule.

## Dependencies

- **`altair`** — new runtime dependency (`uv add altair`). First charting
  library this project has needed; chosen per the rationale in the brief
  (Altair's minimalist defaults fit a triage dashboard better than
  Plotly's export/3D/maps strengths, which aren't needed here).
- **No new dependency for the folder picker** — built entirely on
  `streamlit.components.v1.html`, already part of the installed `streamlit`
  package (1.60.0).
- **`st.segmented_control` and `st.dialog`** — both stable, built-in
  Streamlit 1.60.0 widgets; no version bump needed beyond what's already
  pinned.
- **`hypothesis`** (dev-only, future) — would be added under
  `[dependency-groups] dev` when the deferred testing phase starts; not
  required for this design to be implementable.

## Configuration Changes (`config.py`)

```python
# ── Additional pipeline output filenames (curated views) ────────────────────

REPORT_MIGRATION_STRATEGY: str = "report_migration_strategy.csv"
"""Per-unit migration strategy report, sorted by Priority_Num. NOT
pre-aggregated by strategy — one row per unit, grouped visually by sort
order only."""

COMMON_COUPLING: str = "common_coupling.csv"
"""Common-block coupling report. NOTE: real filename has no 'report_' prefix."""

REPORT_CLONES: str = "report_clones.csv"
"""Duplicate/near-duplicate unit detection report."""

# ── Upload validation (zip + folder mechanisms) ──────────────────────────────

MAX_FILE_SIZE_MB: int = 200
"""Per-file size cap enforced uniformly across all three upload mechanisms.
Mirrors Streamlit's platform default (server.maxUploadSize) that already
protects st.file_uploader; enforced explicitly in Python here because the
folder-selection mechanism bypasses that widget entirely.

Note: the existing MAX_UPLOAD_SIZE_MB constant is currently unused by
app.py (verified) and is left untouched by this design — it is not the
constant enforcing the 200MB/file cap described in the brief.
"""

# ── Tier / status color mapping (shared across charts, badges, cards) ───────

TIER_ORDER: list[str] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "DEAD_CODE"]
"""Canonical severity ordering, used for sorting and chart axis/color domains."""

TIER_COLORS: dict[str, str] = {
    "CRITICAL": "#D64545",
    "HIGH": "#E8874A",
    "MEDIUM": "#E8C547",
    "LOW": "#5B9BD5",
    "DEAD_CODE": "#9AA5B1",
}
"""Hex color per tier, shared by summary cards, both charts, and table/modal
badges so tier color is visually consistent everywhere it appears."""

REACHABILITY_COLORS: dict[str, str] = {
    "REACHABLE": "#5B9BD5",
    "UNREACHABLE": "#D64545",
    "ENTRY_POINT": "#E8874A",
}
"""Hex color per reachability status (REACHABLE=blue, UNREACHABLE=red,
ENTRY_POINT=orange — matched to the reference mockups), shared by the
Overview table badge and the Drilldown Reachability section badge."""
```

All four new constants follow the existing `config.py` conventions from
`standards.md`: UPPER_SNAKE_CASE, typed, PEP 257 docstring immediately
below, grouped under `# ──` banners.

## Note on visual reference

The mockups in `.docs/ui_mockups/` (overview empty/filled/modal, drilldown
dropdown open/closed, executive-summary scroll positions, report-explorer
per-tab) were reviewed against this design after initial approval. Several
mockup details predate design decisions already made and resolved during
this project (e.g. the original 4-metric Complexity section with "Nesting
depth"/"Executable statements", the pre-aggregated Migration Strategy table
shape, invented column sets for Common Coupling/Clones, the "report_"
prefix on the Common Coupling tab) — those mockup details are superseded by
this design and were not backported. Where the mockups showed a genuinely
new, non-conflicting detail (run ID, results header subtitle, tier card
percentages, exact chart titles, full LAST RUN format, donut chart choice,
Reachability badge colors, AI Insights as a disabled placeholder nav item),
this design was updated to match, as reflected throughout this document.

## Note on data source of truth

Column structures, data types, and enum value sets for all Forti4D reports
are grounded in the official documentation at
`.docs/forti4d-reference/forti4d/doc/` (`architecture.md`,
`interpretation.md`, `scripts/*.md` — one file per pipeline module),
copied into the repo as the authoritative reference. This documentation
takes priority over inferences drawn only from sample CSV output, since a
single sample run cannot be assumed to exercise every possible value of
every column (e.g. `Clone_Status`'s closed enum, confirmed directly from
`scripts/prioritization.md` rather than assumed from the sample's blank/
DIVERGED/SIMILAR/IDENTICAL rows alone). Sample data in
`.docs/sample_outputs/` remains useful for concrete values and edge cases
(e.g. the `calc_growth` cross-file `Unit` collision) but is secondary to
the documentation for structural claims.
