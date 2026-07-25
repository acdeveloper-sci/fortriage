# Requirements Document

## Introduction

This document defines the functional requirements for the Dashboard Curated
Views feature, derived from the approved design document. The feature
replaces ForTriage's single raw-table MVP with four curated views —
Overview, Drill-down, Executive Summary, and Report Explorer — navigable
from a persistent sidebar, plus a multi-mechanism upload flow (direct
files, `.zip`) that feeds a single analysis run. A third mechanism
(folder picker) was evaluated and dropped from scope — see Requirement 3.

## Glossary

- **Dashboard**: The ForTriage Streamlit application that hosts the curated
  views described in this document.
- **Sidebar_Navigation**: The persistent sidebar component (`app.py`) that
  lists the navigation entries (Overview, Drill-down, Executive Summary, AI
  Insights, Report Explorer) and dispatches the active view.
- **Overview_View**: The view module (`views/overview.py`) responsible for
  the empty-state upload flow and, after a run, the results-state summary
  cards, charts, and filterable table.
- **Drilldown_View**: The view module (`views/drilldown.py`) responsible
  for rendering single-unit detail cross-referenced with tier and score.
- **Executive_Summary_View**: The view module
  (`views/executive_summary.py`) responsible for rendering
  `PROJECT_SUMMARY.md` content as KPI cards and literal markdown sections.
- **Report_Explorer_View**: The view module (`views/report_explorer.py`)
  responsible for tab-switching between three additional corpus-level
  reports.
- **Upload_Merger**: The `uploads.py` component responsible for merging
  staged files from the direct and zip upload mechanisms and applying
  filename exclusions. A third mechanism (folder picker) was evaluated and
  dropped from scope (see Requirement 3).
- **Session_State_Manager**: The `state.py` component responsible for
  initializing, updating, and resetting `session_state` keys.
- **Analysis_In_Progress**: The boolean `analysis_in_progress` session_state
  flag that is `True` from the moment a user clicks "Run analysis" until
  `run_pipeline` returns or raises, and `False` otherwise; used to prevent a
  second concurrent invocation of `run_pipeline` for the same run.
- **Unit_Modal**: The `components/unit_modal.py` dialog that previews a
  single unit's detail from the Overview table before handing off to
  Drill-down.
- **Chart_Renderer**: The `components/charts.py` module that builds the two
  independent Altair chart objects shown in Overview.
- **Metric_Bar_Component**: The `components/metric_bar.py` function that
  renders a labeled, proportional horizontal bar for a single metric.
- **Pipeline_Result**: The data object returned by `run_pipeline()`, holding
  the six report data sources produced by the current analysis run.
- **Prioritization_Report**: The `report_prioritization.csv` data source
  (17 columns, one row per unit, including `Priority`, `Score`, `File`,
  `Unit`, `Type`, `CC`, `Fan_In`, `Pct_Legacy`, `Reachability_Status`,
  `Clone_Status`, `Strategy`).
- **Consolidated_Report**: The `report_consolidated.csv` data source (34
  columns, one row per unit, including `File`, `Unit`, `Type`, `CC`, `LOC`,
  `SLOC_net`, `Fan_In`, `Fan_Out`, `N_Common_Blocks`, `Pct_Comment`,
  `CC_SLOC`, `Status`, `Via_Entry_Points`, `Pct_Legacy`).
- **Project_Summary**: The `PROJECT_SUMMARY.md` data source, a markdown
  document whose sections are delimited by `## N. Title` headings.
- **Migration_Strategy_Report**: The `report_migration_strategy.csv` data
  source (14 columns, one row per unit, sorted by `Priority_Num`).
- **Common_Coupling_Report**: The `common_coupling.csv` data source (6
  columns, one row per common block).
- **Clones_Report**: The `report_clones.csv` data source (8 columns, one
  row per detected clone pair).
- **Unit_Key**: The composite `(File, Unit)` tuple used to identify a
  single program unit uniquely across the corpus; `Unit` alone is not
  unique.

## Requirements

### Requirement 1: Sidebar navigation and view dispatch

**User Story:** As a user, I want a persistent sidebar to navigate between
curated views, so that I can move between Overview, Drill-down, Executive
Summary, and Report Explorer without losing my analysis results.

#### Acceptance Criteria

1. THE Sidebar_Navigation SHALL display navigation entries for Overview,
   Drill-down, Executive Summary, AI Insights, and Report Explorer.
2. WHILE Pipeline_Result is `None`, THE Sidebar_Navigation SHALL render the
   Drill-down, Executive Summary, and Report Explorer entries as disabled.
3. THE Sidebar_Navigation SHALL render the AI Insights entry as disabled
   regardless of Pipeline_Result state.
4. IF a user clicks a disabled navigation entry, THEN THE
   Sidebar_Navigation SHALL leave `current_view` unchanged.
5. WHEN a user clicks an enabled navigation entry, THE Dashboard SHALL set
   `current_view` to the corresponding view and render that view on the
   next rerun.
6. WHILE Pipeline_Result is `None`, IF `current_view` identifies
   Drill-down, Executive Summary, or Report Explorer, THEN THE
   corresponding view SHALL render a fallback message prompting the user to
   run an analysis, instead of its normal content.

### Requirement 2: Last-run summary and reset

**User Story:** As a user, I want to see summary information about my last
run in the sidebar and start a new analysis, so that I know what was
analyzed and can begin again cleanly.

#### Acceptance Criteria

1. WHILE Pipeline_Result is not `None`, THE Sidebar_Navigation SHALL
   display a "LAST RUN" label, the file and unit counts formatted as
   `"{file_count} files · {unit_count} units"`, and the run completion
   timestamp formatted as `YYYY-MM-DD HH:MM:SS`.
2. WHILE Pipeline_Result is not `None`, THE Sidebar_Navigation SHALL
   display a "New Analysis" button.
3. WHEN a user clicks "New Analysis", THE Session_State_Manager SHALL reset
   every `session_state` key to its documented default value.
4. AFTER `reset_session_state` executes, THE Overview_View SHALL render its
   empty state and THE Sidebar_Navigation SHALL disable the Drill-down,
   Executive Summary, and Report Explorer entries.

### Requirement 3: Multi-mechanism upload merging

**User Story:** As a user, I want to add analysis source files through
direct file selection or a `.zip` archive, so that I can build my corpus
using whichever mechanism is convenient.

> **Scope decision — folder-picker mechanism dropped.** An earlier version
> of this requirement specified a third mechanism: a custom folder-picker
> component (`components/folder_picker.py`) wrapping a native
> `<input type="file" webkitdirectory multiple>` inside
> `st.components.v1.html`. During implementation this was found to be
> non-functional: `st.components.v1.html` renders a static iframe with no
> return-value bridge back to Python — the `Streamlit.setComponentValue()`
> mechanism it would need only exists for components registered via
> `st.components.v1.declare_component`, which requires a compiled
> JavaScript/TypeScript frontend build (Node.js/npm toolchain). Building
> that frontend was evaluated and rejected for this project: it introduces
> a build toolchain foreign to the project's Python-only conventions
> (`tech.md`), is roughly the size of its own implementation effort, and
> is not required, since the `.zip` mechanism (Requirement 3.2) already
> covers the same "upload an entire folder of source files" use case
> without that limitation. This is a deliberate, documented scope decision
> — the same category as "AI Insights" being permanently out of scope —
> not silent technical debt. The direct and `.zip` mechanisms below fully
> cover file staging for this spec.

#### Acceptance Criteria

1. WHEN a user selects files through the direct multi-file uploader, THE
   Upload_Merger SHALL stage those files by name.
2. WHEN a user uploads a `.zip` archive, THE Upload_Merger SHALL extract
   entries whose extension is in `ALLOWED_EXTENSIONS`, preserve each
   entry's relative subfolder path, and stage the result — subject to the
   path-containment check in Requirement 3.5. Subfolder structure is
   preserved (not flattened) because Forti4D distinguishes files by their
   real path internally, even though report columns only display the
   basename.
4. FOR ALL filenames staged by more than one upload mechanism, THE
   Upload_Merger SHALL retain the entry from the earliest-checked mechanism
   in the order direct, then zip, and discard the later duplicate.
5. IF a zip entry's path, resolved against a fixed virtual root, would
   escape that root (a `..` traversal or an absolute path), THEN THE
   Upload_Merger SHALL exclude that entry from staging entirely, rather
   than admitting it under a flattened basename.
6. IF a zip entry exceeds `MAX_FILE_SIZE_MB`, THEN THE Upload_Merger SHALL
   exclude that entry from staging and THE Dashboard SHALL display a
   single aggregate warning listing the skipped filenames.
7. IF a zip entry's extension is absent from `ALLOWED_EXTENSIONS`, THEN THE
   Upload_Merger SHALL exclude that entry from staging without displaying a
   per-file error dialog.
8. WHEN a user removes a staged-file chip, THE Upload_Merger SHALL add that
   filename to `excluded_filenames` and SHALL omit that filename from the
   merged result regardless of which mechanism staged it.
9. IF two or more staged files share a basename after being sourced from
   different subfolders of the same `.zip` archive, THEN THE Dashboard
   SHALL display a warning noting the ambiguity (Forti4D analyzes each
   file separately, but the `File` column in its reports may not
   distinguish them from each other) without excluding either file.

### Requirement 4: Overview empty-state and analysis run

**User Story:** As a user, I want to stage my source files and trigger an
analysis run, so that I can generate results to explore in the curated
views.

#### Acceptance Criteria

1. WHILE Pipeline_Result is `None`, THE Overview_View SHALL render the
   direct multi-file uploader, the zip uploader, the folder picker, and the
   current merged staged-file list as removable chips.
2. WHILE Pipeline_Result is `None`, THE Overview_View SHALL render a "Run
   analysis" button.
3. WHEN a user clicks "Run analysis", THE Overview_View SHALL set
   Analysis_In_Progress to `True` and SHALL invoke `run_pipeline` with the
   merged staged files.
4. WHILE Analysis_In_Progress is `True`, THE Overview_View SHALL render the
   "Run analysis" button as disabled or SHALL replace it with a
   running/loading indicator, so that a second concurrent invocation of
   `run_pipeline` for the same run cannot be triggered.
5. WHILE Pipeline_Result is not `None`, THE Overview_View SHALL NOT
   invoke `run_pipeline` again until the user clicks "New Analysis" to
   reset the session state.
6. WHEN `run_pipeline` completes successfully, THE Overview_View SHALL set
   `pipeline_result`, `last_run_completed_at`, and `run_id` in session
   state, and SHALL set Analysis_In_Progress to `False`.
7. IF `run_pipeline` raises a `PipelineError`, THEN THE Overview_View SHALL
   display an error message containing the forti4d stderr tail, SHALL
   leave `pipeline_result` unset, and SHALL set Analysis_In_Progress to
   `False`.
8. IF `run_pipeline` raises `FileNotFoundError` for a required report file,
   THEN THE Overview_View SHALL display an error naming the missing file,
   SHALL leave `pipeline_result` unset, and SHALL set Analysis_In_Progress
   to `False`.

### Requirement 5: Overview results summary and charts

**User Story:** As a user, I want an at-a-glance summary and visual
breakdown of my analysis results, so that I can quickly gauge the overall
health of the corpus.

#### Acceptance Criteria

1. WHILE Pipeline_Result is not `None`, THE Overview_View SHALL render a
   results header containing the title "Overview", a subtitle stating the
   unit count and source file count, and the current `run_id`.
2. WHILE Pipeline_Result is not `None`, THE Overview_View SHALL render five
   tier summary cards, each displaying that tier's unit count and its
   percentage share of the corpus.
3. WHILE Pipeline_Result is not `None`, THE Overview_View SHALL render two
   charts titled "Distribution by tier" and "Complexity vs. coupling".
4. FOR ALL states of the table's search, type, and tier filters, THE
   Chart_Renderer SHALL compute both charts from the complete, unfiltered
   Prioritization_Report of the current run.
5. THE Chart_Renderer SHALL render the tier distribution chart and the
   complexity/coupling scatter chart as two independent chart objects, each
   with its own render call and without a shared selection between them.

### Requirement 6: Overview results filterable table

**User Story:** As a user, I want to filter and search the results table,
so that I can focus on the subset of units relevant to my current triage
task.

#### Acceptance Criteria

1. WHILE Pipeline_Result is not `None`, THE Overview_View SHALL render a
   table of Prioritization_Report rows together with a search filter, a
   type filter, and a tier filter.
2. FOR ALL combinations of search text, type filter, and tier filter, THE
   Overview_View SHALL display exactly the rows satisfying all three filter
   predicates simultaneously.
3. WHEN a user resets one filter to its default value while the other two
   remain non-default, THE Overview_View SHALL only add previously-hidden
   rows back to the visible set, and SHALL keep every row already visible
   under the other two filters visible.
4. THE Overview_View SHALL display a "Showing X of Y" indicator where X is
   the count of currently visible rows and Y is the total row count for the
   current run.
5. THE Overview_View SHALL render only the eleven verified columns
   (`Priority`, `Score`, `File`, `Unit`, `Type`, `CC`, `Fan_In`,
   `Pct_Legacy`, `Reachability_Status`, `Clone_Status`, `Strategy`) in the
   table.
6. IF the current filter combination matches zero rows, THEN THE
   Overview_View SHALL still render all eleven column headers with an
   empty row body, rather than omitting the table.

### Requirement 7: Overview unit detail modal

**User Story:** As a user, I want to preview a unit's detail directly from
the Overview table, so that I can decide whether to open the full
Drill-down view for that unit.

#### Acceptance Criteria

1. WHERE row-click preview is enabled, WHEN a user selects a table row, THE
   Overview_View SHALL open Unit_Modal for that row's Unit_Key.
2. THE Unit_Modal SHALL render the header (`Unit`, `File`, `Type`) and grid
   (`Score`, `CC`, `Fan_In`, `Pct_Legacy`, `Reachability_Status`,
   `Clone_Status`, `Strategy`) from the single Prioritization_Report row
   matching that Unit_Key.
3. WHEN a user clicks "Open full drill-down ->" inside Unit_Modal, THE
   Session_State_Manager SHALL set `selected_unit` to that Unit_Key and set
   `current_view` to Drill-down.
4. WHEN `current_view` becomes Drill-down as a result of the modal
   handoff, THE Drilldown_View SHALL pre-select the unit selector to the
   Unit_Key stored in `selected_unit`.
5. WHERE row-click preview is not implemented, THE Overview_View SHALL
   still render and filter the table normally, and THE Drilldown_View
   SHALL treat `selected_unit` as `None` by default.

### Requirement 8: Drill-down single-unit detail

**User Story:** As a user, I want to inspect a single unit's full metrics,
so that I can understand its complexity, coupling, density, and
reachability in detail.

#### Acceptance Criteria

1. WHILE Pipeline_Result is not `None`, THE Drilldown_View SHALL render a
   searchable unit selector built from Consolidated_Report rows.
2. WHILE `selected_unit` is `None`, THE Drilldown_View SHALL default the
   unit selector to the alphabetically first unit, and that default
   selection SHALL become the explicitly selected unit for that render.
3. THE Drilldown_View SHALL determine the tier and score only for the
   currently selected unit — never before a unit (default or
   modal-handoff) has become the selected unit — by matching both `File`
   and `Unit` of Unit_Key against the Prioritization_Report.
4. IF no Prioritization_Report row matches the selected Unit_Key, THEN THE
   Drilldown_View SHALL display "—" for tier and score and SHALL still
   render the remaining body sections.
5. THE Drilldown_View SHALL render Complexity (`CC`, `LOC`, `SLOC_net`),
   Coupling (`Fan_In`, `Fan_Out`, `N_Common_Blocks`), and Density
   (`Pct_Comment`, `CC_SLOC`) sections as metric bars sourced from the
   Consolidated_Report.
6. THE Drilldown_View SHALL render a Reachability section containing the
   `Status` badge, the `Via_Entry_Points` chip list (or "—" when empty),
   and a `Pct_Legacy` bar.
7. THE Drilldown_View SHALL limit rendered unit detail to the Complexity,
   Coupling, Density, and Reachability sections and the header tier/score,
   excluding `Clone_Status` and `Strategy`.

### Requirement 9: Metric bar proportional scaling

**User Story:** As a user, I want each metric bar's length to reflect the
worst case observed in my current analysis, so that I can judge a unit's
metrics relative to the rest of the corpus.

#### Acceptance Criteria

1. THE Metric_Bar_Component SHALL render a bar whose fill proportion equals
   the unit's value divided by the maximum value of that column across the
   entire Consolidated_Report for the current run.
2. IF the maximum value of a metric column for the current run is zero,
   THEN THE Metric_Bar_Component SHALL render a 0%-filled bar without
   performing a division by zero.

### Requirement 10: Executive Summary rendering

**User Story:** As a user, I want to read the project's executive summary
as KPI cards and formatted sections, so that I can get a high-level
narrative of the analysis without leaving the dashboard.

#### Acceptance Criteria

1. WHEN Pipeline_Result is not `None`, THE Executive_Summary_View SHALL
   split Project_Summary text on `## N. Title` headings into a mapping
   keyed by the section numbers physically present in the text.
2. THE Executive_Summary_View SHALL render section 1 as KPI cards parsed
   from its `- **Label**: Value` bullet lines.
3. THE Executive_Summary_View SHALL render every other section present in
   the mapping, in ascending numeric order, as literal markdown identical
   to the source text.
4. IF a section number is absent from Project_Summary, THEN THE
   Executive_Summary_View SHALL omit that number from the rendered page
   and SHALL keep the numbering of the remaining sections exactly as
   authored, without renumbering or gap-filling.
5. IF a KPI bullet is missing from section 1, THEN THE Executive_Summary_View
   SHALL display "—" for that KPI card, and the remaining KPI cards SHALL
   still render.

### Requirement 11: Report Explorer tabbed reports

**User Story:** As a user, I want to browse the additional migration
strategy, common coupling, and clone reports in one place, so that I can
explore corpus-level findings beyond the main prioritization table.

#### Acceptance Criteria

1. WHEN Pipeline_Result is not `None`, THE Report_Explorer_View SHALL
   render a segmented control with three options: Migration Strategy,
   Common Coupling, and Clones.
2. WHEN a user selects one of the three options, THE Report_Explorer_View
   SHALL set `report_explorer_tab` and render the corresponding report as a
   table.
3. THE Report_Explorer_View SHALL render Migration_Strategy_Report rows in
   their existing file order, without re-grouping or aggregating by
   `Strategy`.
4. THE Report_Explorer_View SHALL render only the verified columns for the
   active report — 14 for Migration_Strategy_Report, 6 for
   Common_Coupling_Report, or 8 for Clones_Report — with no additional
   columns.

### Requirement 12: Session state lifecycle

**User Story:** As a user, I want my navigation and analysis state to
persist correctly for the duration of my session, so that switching views
or starting a new analysis behaves predictably.

#### Acceptance Criteria

1. THE Session_State_Manager SHALL initialize every `session_state` key to
   its documented default only when that key is not already present.
2. WHEN a user clicks "New Analysis", THE Session_State_Manager SHALL reset
   `pipeline_result`, `current_view`, `selected_unit`, `overview_filters`,
   `excluded_filenames`, `report_explorer_tab`, `last_run_completed_at`,
   `run_id`, `modal_unit`, and `analysis_in_progress` to their defaults
   within the same operation.
3. THE Session_State_Manager SHALL preserve `session_state` values across
   reruns for the lifetime of the current browser session and SHALL NOT
   carry values over to a separate browser session.
4. WHEN a user clicks "Open full drill-down ->" in Unit_Modal, THE
   Session_State_Manager SHALL update `selected_unit` and `current_view`
   without altering any other `session_state` key.

### Requirement 13: Rendered data integrity across views

**User Story:** As a developer maintaining the dashboard, I want every view
to render only verified, real columns from each report, so that the
dashboard never displays fabricated or stale data.

#### Acceptance Criteria

1. FOR ALL columns rendered by Overview_View, Drilldown_View,
   Executive_Summary_View, or Report_Explorer_View through any table,
   metric, badge, or chip-list widget, THE Dashboard SHALL render only
   column names present in the corresponding report's verified column list.
2. THE Drilldown_View SHALL cross-reference tier and score using Unit_Key
   exclusively, and SHALL NOT substitute a lookup that matches `Unit` alone
   when a `File` mismatch would otherwise be masked.
