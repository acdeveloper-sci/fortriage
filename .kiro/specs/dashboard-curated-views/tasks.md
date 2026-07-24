# Implementation Plan: Dashboard Curated Views

## Overview

Convert the feature design into a series of prompts for a code-generation LLM
that will implement each step with incremental progress. Each prompt builds on
the previous prompts, ending with `app.py` wired to dispatch across the four
curated views. There is no hanging or orphaned code that isn't integrated
into a previous step. Tasks focus only on writing, modifying, or testing
code — all in Python, per the project's existing (non-negotiable) language
and flat-package conventions from `structure.md`/`standards.md`.

## Tasks

- [x] 1. Set up dependencies and extend configuration
  - [x] 1.1 Add `altair` runtime dependency and `hypothesis` dev dependency to `pyproject.toml`
    - Add `altair` to `[project.dependencies]` and `hypothesis` to `[dependency-groups] dev`, pinned per existing style
    - _Requirements: 5.3, 5.5_
  - [x] 1.2 Extend `fortriage/config.py` with new constants
    - Add `REPORT_MIGRATION_STRATEGY`, `COMMON_COUPLING`, `REPORT_CLONES` filenames; `MAX_FILE_SIZE_MB`; `TIER_ORDER`; `TIER_COLORS`; `REACHABILITY_COLORS` — each UPPER_SNAKE_CASE, typed, with a PEP 257 docstring, grouped under `# ──` banners per existing convention
    - _Requirements: 3.3, 3.6, 5.2, 5.3, 8.6, 11.4_

- [ ] 2. Extend pipeline data layer
  - [ ] 2.1 Extend `PipelineResult` and `run_pipeline` in `fortriage/pipeline.py`
    - Add `migration_strategy`, `common_coupling`, and `clones` DataFrame fields to `PipelineResult`
    - Load all three via `_read_csv` before temp dirs are cleaned up; preserve the existing all-or-nothing behavior (any missing required file raises `FileNotFoundError` before `PipelineResult` is constructed)
    - _Requirements: 4.8, 11.3, 11.4_
  - [ ]* 2.2 Write unit tests for pipeline extension
    - Test that a missing `report_migration_strategy.csv`, `common_coupling.csv`, or `report_clones.csv` each raises `FileNotFoundError` naming that file, and that a complete successful run populates all six `PipelineResult` fields
    - _Requirements: 4.8, 11.3, 11.4_

- [x] 3. Implement session state management (`state.py`)
  - [x] 3.1 Implement `init_session_state` and `reset_session_state` in `fortriage/state.py`
    - Define the documented default for every session key (`pipeline_result`, `analysis_in_progress`, `current_view`, `selected_unit`, `overview_filters`, `excluded_filenames`, `report_explorer_tab`, `last_run_completed_at`, `run_id`, `modal_unit`)
    - `init_session_state` sets a key only if not already present; `reset_session_state` sets every key back to its default in one call
    - _Requirements: 2.3, 12.1, 12.2, 12.3_
  - [ ]* 3.2 Write property test for session state reset
    - **Property 5: New Analysis reset is complete**
    - **Validates: Requirements 2.3, 2.4, 12.2**
    - Generate arbitrary prior `session_state` dicts (arbitrary `pipeline_result` presence, arbitrary filter/exclusion/tab values) and assert every key equals its documented default after `reset_session_state()` runs
  - [ ]* 3.3 Write unit tests for `init_session_state` idempotency
    - Test that calling `init_session_state` when keys already hold non-default values leaves those values untouched, and that calling it on an empty `session_state` sets every documented default
    - _Requirements: 12.1, 12.3_

- [ ] 4. Implement upload merging (`uploads.py`)
  - [ ] 4.1 Implement `StagedFile` and `extract_zip_entries` in `fortriage/uploads.py`
    - `StagedFile` is a frozen dataclass with `name: str`, `data: bytes`, and a `getbuffer()` method
    - `extract_zip_entries` keeps only entries whose extension is in `ALLOWED_EXTENSIONS`, flattens every entry's path to its basename (zip-slip mitigation), and drops entries exceeding `MAX_FILE_SIZE_MB`
    - _Requirements: 3.2, 3.5, 3.6, 3.7_
  - [ ] 4.2 Implement `merge_upload_sources` in `fortriage/uploads.py`
    - Merge direct files, zip entries, and folder files into a deduplicated `list[StagedFile]`, keeping the earliest-checked mechanism's entry (direct, then zip, then folder) for any repeated filename
    - Remove every filename present in `excluded_filenames` from the result regardless of source mechanism
    - _Requirements: 3.1, 3.3, 3.4, 3.8_
  - [ ]* 4.3 Write unit tests for `uploads.py`
    - Test dedup precedence (direct beats zip beats folder) for a filename staged by all three mechanisms, exclusion removing a filename regardless of source, zip-slip entries (`../`, absolute paths) written only by basename, oversized entries excluded, and non-allowlisted extensions excluded without raising
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_

- [ ] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 6. Implement shared render components
  - [x] 6.1 Implement `components/metric_bar.py`
    - `render_metric_bar(label, value, max_value, unit="")` renders a labeled proportional bar; when `max_value == 0`, render a 0%-filled bar without dividing by zero
    - _Requirements: 9.1, 9.2_
  - [ ]* 6.2 Write unit tests for `metric_bar`
    - Test the zero-max-value edge case renders a 0%-filled bar without raising, and that fill proportion equals `value / max_value` for representative non-zero cases
    - _Requirements: 9.1, 9.2_
  - [ ] 6.3 Implement `components/badges.py`
    - `render_tier_badge(tier)` using `TIER_COLORS`, `render_reachability_badge(status)` using `REACHABILITY_COLORS`, `render_chip_list(items)` rendering "—" for an empty list
    - _Requirements: 7.2, 8.6_
  - [ ] 6.4 Implement `components/charts.py`
    - `tier_distribution_chart(prioritization)`: donut chart (`mark_arc`) over `TIER_ORDER`/`TIER_COLORS`
    - `cc_fanin_scatter_chart(prioritization)`: scatter (`mark_circle`) of `CC` vs `Fan_In`, colored by `Priority`, sized by `Pct_Legacy`, with `.interactive()`
    - Both return fully independent `alt.Chart` objects — never composed via `hconcat`/`vconcat`/`layer`/shared `on_select`
    - _Requirements: 5.3, 5.5_
  - [ ] 6.5 Implement `components/folder_picker.py`
    - Wrap a native `<input type="file" webkitdirectory multiple>` via `st.components.v1.html`, decoding returned records into `StagedFile`
    - Re-validate every returned file against `ALLOWED_EXTENSIONS` and `MAX_FILE_SIZE_MB` in Python (client-side filtering is not trusted)
    - _Requirements: 3.3_
  - [ ] 6.6 Implement `components/unit_modal.py`
    - `open_unit_modal(file, unit)` as an `@st.dialog`: look up the single matching `report_prioritization.csv` row by `(File, Unit)`, render header/grid/footer, and on "Open full drill-down ->" set `state.selected_unit` and `state.current_view` via `state.py` without altering any other session key
    - _Requirements: 7.1, 7.2, 7.3, 12.4_

- [ ] 7. Implement `views/overview.py`
  - [ ] 7.1 Implement Overview empty-state upload flow and run-analysis handler
    - Render the direct multi-file uploader, zip uploader, `folder_picker.render()`, and the merged staged-file list as removable chips (via `uploads.merge_upload_sources`)
    - On "Run analysis" click: set `analysis_in_progress = True` before invoking `run_pipeline`, disable the button (or show a spinner) while `True`, and reset `analysis_in_progress = False` on every exit path (success, `PipelineError`, `FileNotFoundError`) via `try/finally`
    - On success set `pipeline_result`, `last_run_completed_at`, `run_id`; on `PipelineError` show the stderr tail and leave `pipeline_result` unset; on `FileNotFoundError` name the missing file and leave `pipeline_result` unset
    - _Requirements: 3.1, 3.3, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8_
  - [ ]* 7.2 Write unit tests for the run-analysis handler
    - **Property 9: Run analysis cannot be invoked concurrently for the same run**
    - **Validates: Requirements 4.4, 4.6, 4.7, 4.8**
    - Test that `analysis_in_progress` is `True` for the duration of a mocked `run_pipeline` call and `False` again after each of the three exit paths (success, `PipelineError`, `FileNotFoundError`), and that a click while `analysis_in_progress` is `True` does not invoke `run_pipeline` a second time
  - [ ] 7.3 Implement Overview results-state header, summary cards, and charts
    - Render title "Overview", subtitle with unit/file counts, and `run_id`
    - Render five tier summary cards (count + % share) and both Altair charts, each computed from the complete, unfiltered `report_prioritization.csv` of the current run and rendered via its own `st.altair_chart` call
    - _Requirements: 5.1, 5.2, 5.3, 5.5_
  - [ ]* 7.4 Write property test for chart data independence from filters
    - **Property 8: Charts always reflect the full corpus, independent of table filters**
    - **Validates: Requirements 5.4**
    - Generate arbitrary `(search, type, tier)` filter states and assert the DataFrame passed to both chart builder functions is always the full, unfiltered `report_prioritization.csv` regardless of filter state
  - [ ] 7.5 Implement Overview filterable table
    - Render the eleven verified columns with combinable search/type/tier filters and a "Showing X of Y" indicator; render all eleven headers with an empty body when zero rows match
    - _Requirements: 6.1, 6.2, 6.4, 6.5, 6.6_
  - [ ]* 7.6 Write property test for filter combination
    - **Property 1: Filter combination narrows, never replaces**
    - **Validates: Requirements 6.2, 6.3, 6.4**
    - Generate arbitrary `(search, type, tier)` triples over a fixed corpus fixture; assert the visible set equals the intersection of the three individual predicates, and that relaxing any one filter to its default only adds rows back without hiding rows still matching the other two filters
  - [ ] 7.7 Wire table row-click to `unit_modal` and modal-to-Drilldown handoff
    - Wire `st.dataframe(..., on_select="rerun", selection_mode="single-row")` to `components.unit_modal.open_unit_modal()`; when no row-click handling is present, the table still renders and filters normally
    - _Requirements: 7.1, 7.2, 7.3, 7.5_
  - [ ]* 7.8 Write property test for modal-to-Drilldown handoff
    - **Property 6: Modal to Drill-down handoff selects the intended unit**
    - **Validates: Requirements 7.3, 7.4**
    - Generate arbitrary `(file, unit)` pairs present in a fixture corpus; simulate the modal's "Open full drill-down ->" action and assert the next Drilldown render's pre-selected value corresponds exactly to that pair, regardless of any previously selected unit

- [ ] 8. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 9. Implement `views/drilldown.py`
  - [ ] 9.1 Implement fallback message, unit selector, and default selection
    - WHILE `pipeline_result` is `None`, render a fallback message instead of body content
    - Build the searchable unit selector from `report_consolidated.csv` rows; default to the alphabetically first unit when `selected_unit` is `None`, otherwise pre-select `selected_unit`
    - _Requirements: 1.6, 8.1, 8.2_
  - [ ] 9.2 Implement `_lookup_tier_and_score` cross-reference and header rendering
    - Match both `File` and `Unit` against `report_prioritization.csv`; render "—" for tier and score when no match exists, without raising
    - _Requirements: 8.3, 8.4, 13.2_
  - [ ]* 9.3 Write unit test for cross-file `Unit` collision
    - Test `_lookup_tier_and_score` against a fixture where the same `Unit` name (e.g. `calc_growth`) appears in two different files with different scores, asserting the correct file-specific row is returned for each
    - _Requirements: 8.3, 13.2_
  - [ ]* 9.4 Write property test for tier/score cross-reference
    - **Property 2: Tier/score cross-reference is keyed by (File, Unit), never Unit alone**
    - **Validates: Requirements 8.3, 13.2**
    - Generate arbitrary corpora containing intentionally colliding `Unit` names across distinct `File` values and assert `_lookup_tier_and_score` never returns another file's row for the requested `(File, Unit)` pair
  - [ ] 9.5 Implement Complexity, Coupling, Density, and Reachability body sections
    - Render `CC`/`LOC`/`SLOC_net`, `Fan_In`/`Fan_Out`/`N_Common_Blocks`, and `Pct_Comment`/`CC_SLOC` as metric bars from `report_consolidated.csv`; render the Reachability `Status` badge, `Via_Entry_Points` chip list ("—" when empty), and `Pct_Legacy` bar
    - Never render `Clone_Status` or `Strategy`
    - _Requirements: 8.5, 8.6, 8.7, 13.1_
  - [ ]* 9.6 Write unit tests for Drilldown's rendered column set
    - **Property 4: Rendered columns match the verified real structure exactly (Drilldown slice)**
    - **Validates: Requirements 13.1, 8.7**
    - Test that Drilldown never renders `Clone_Status` or `Strategy`, and that every column/label used by its render functions is a member of `report_consolidated.csv`'s verified column list

- [ ] 10. Implement `views/executive_summary.py`
  - [ ] 10.1 Implement fallback message and `_split_markdown_sections`
    - WHILE `pipeline_result` is `None`, render a fallback message instead of body content
    - Split `project_summary` text on `## N. Title` headings into a `dict[int, str]` keyed exactly by the section numbers physically present in the text
    - _Requirements: 1.6, 10.1, 10.4_
  - [ ]* 10.2 Write property test for section splitting
    - **Property 7: Executive Summary never renumbers or fills gaps**
    - **Validates: Requirements 10.1, 10.4**
    - Generate markdown text with arbitrary subsets of section numbers present as `## N. Title` headings and assert the returned key set is exactly that subset, never renumbered or gap-filled
  - [ ] 10.3 Implement `_parse_global_metrics` and KPI card rendering
    - Parse `- **Label**: Value` bullets from section 1; render each as a KPI card, displaying "—" for any missing bullet while the remaining KPI cards still render
    - _Requirements: 10.2, 10.5_
  - [ ]* 10.4 Write unit test for missing-KPI-bullet edge case
    - Test that a section-1 fixture missing one of the four documented KPI bullets renders "—" for that card only, with the other three cards rendering their real values
    - _Requirements: 10.5_
  - [ ] 10.5 Implement literal markdown rendering of remaining sections
    - Render every other section present in the split mapping, in ascending numeric order, as literal markdown identical to the source text
    - _Requirements: 10.3_

- [ ] 11. Implement `views/report_explorer.py`
  - [ ] 11.1 Implement fallback message and segmented-control tab dispatch
    - WHILE `pipeline_result` is `None`, render a fallback message instead of body content
    - Render the three-option segmented control (Migration Strategy / Common Coupling / Clones); on selection, set `report_explorer_tab`
    - _Requirements: 1.6, 11.1, 11.2_
  - [ ] 11.2 Implement per-tab table rendering with verified columns only
    - Render `report_migration_strategy.csv` in its existing file order (no re-grouping/aggregation by `Strategy`); render `common_coupling.csv` and `report_clones.csv` each restricted to their verified column lists (14 / 6 / 8 columns respectively)
    - _Requirements: 11.3, 11.4_
  - [ ]* 11.3 Write unit tests for Report Explorer's rendered column sets
    - **Property 4: Rendered columns match the verified real structure exactly (Report Explorer slice)**
    - **Validates: Requirements 13.1, 11.4**
    - Test that each tab renders exactly its verified column count (14/6/8) with no additional columns, and that Migration Strategy rows preserve file order rather than being grouped by `Strategy`
    - _Requirements: 11.3_

- [ ] 12. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 13. Rewrite `app.py` as router with sidebar navigation
  - [ ] 13.1 Implement sidebar nav buttons with disabled gating
    - Render Overview, Drill-down, Executive Summary, AI Insights, and Report Explorer nav entries; disable Drill-down/Executive Summary/Report Explorer while `pipeline_result is None`; render AI Insights permanently disabled regardless of state
    - _Requirements: 1.1, 1.2, 1.3, 1.5_
  - [ ]* 13.2 Write unit tests for disabled navigation
    - **Property 3: Disabled navigation truly blocks access, not just visually**
    - **Validates: Requirements 1.2, 1.4, 1.6**
    - Test that clicking a disabled nav entry leaves `current_view` unchanged, that clicking an enabled entry updates `current_view`, and that each of Drilldown/Executive Summary/Report Explorer independently renders its fallback message when `pipeline_result is None` even if `current_view` already targets it
  - [ ] 13.3 Implement LAST RUN summary block and "New Analysis" wiring
    - Render the "LAST RUN" label, `"{file_count} files · {unit_count} units"`, and the `YYYY-MM-DD HH:MM:SS` timestamp; render the "New Analysis" button wired to `state.reset_session_state()`
    - _Requirements: 2.1, 2.2, 2.3, 2.4_
  - [ ] 13.4 Implement session-state init and `current_view` dispatch
    - Call `state.init_session_state()` on every rerun; dispatch to `overview.render()`, `drilldown.render()`, `executive_summary.render()`, or `report_explorer.render()` based on `current_view`
    - _Requirements: 1.5, 12.1_

- [ ] 14. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP; they are all testing tasks (unit or property-based) and are not implemented by the coding agent.
- All code is Python, matching the project's existing flat `fortriage/` package layout, snake_case module naming, and Port/Adapter boundary at `pipeline.py` (per `structure.md`/`standards.md`) — no new architectural patterns are introduced.
- Property-based tests use `hypothesis` (added in task 1.1) and correspond one-to-one with the numbered Correctness Properties in `design.md`; each is annotated with its property number and the requirement clauses it validates.
- Properties 3, 4, and 9 are validated with targeted unit/example tests rather than generative property tests, since their input domains are effectively finite (widget disabled/enabled state, a fixed verified-column allowlist, and a fixed set of exit paths) — consistent with the design's own Testing Strategy section.
- Checkpoints ensure incremental validation; ask the user if questions arise at any checkpoint.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "3.1", "6.1"] },
    { "id": 1, "tasks": ["2.1", "4.1", "6.2", "6.3", "6.4", "6.5", "3.2", "3.3", "13.1"] },
    { "id": 2, "tasks": ["2.2", "4.2", "6.6", "9.1", "10.1", "11.1", "13.2", "13.3"] },
    { "id": 3, "tasks": ["4.3", "7.1", "9.2", "10.2", "10.3", "11.2"] },
    { "id": 4, "tasks": ["7.2", "7.3", "9.3", "9.4", "9.5", "10.4", "10.5", "11.3", "13.4"] },
    { "id": 5, "tasks": ["7.4", "7.5", "9.6"] },
    { "id": 6, "tasks": ["7.6", "7.7"] },
    { "id": 7, "tasks": ["7.8"] }
  ]
}
```
