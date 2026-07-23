---
inclusion: always
---

# ForTriage — Product Context

## What it is

ForTriage is a Streamlit dashboard that wraps **Forti4D**, an external open-source
tool (MIT, installed as a dependency) that audits legacy Fortran codebases and
produces ~19 reports (CSV/Markdown) at corpus level.

## Who it's for

- The author, triaging their own Fortran audits.
- Hackathon judges evaluating the dashboard's UX and execution.
- (Longer term) any developer auditing legacy Fortran with Forti4D.

## Problem it solves

Forti4D is a CLI-only tool with no interactive exploration. ForTriage removes
that friction for engineers who need to triage legacy Fortran without installing
or running Forti4D by hand.

## Main flow (current MVP)

1. User uploads Fortran source files through the browser.
2. User clicks "Run analysis" — ForTriage invokes Forti4D as a subprocess
   against those files.
3. Results are shown as a raw prioritization table: tier (CRITICAL / HIGH /
   MEDIUM / LOW / DEAD_CODE), score, and per-unit metrics.

(Planned, not yet built: curated tier-card view, drill-down into the
consolidated report, executive summary tab — see structure.md for what
exists today vs. what's next.)

## What it does NOT do (permanent scope boundaries, not "not yet")

- Never modifies Fortran source code or Forti4D itself — consumed as-is via its
  published console entry point, never edited (not even the copy installed under
  `.venv/`).
- Never persists anything between sessions — each run is isolated and ephemeral.
- Never exposes Forti4D's per-file diagnostic dumps (`audit/`, `blocks/`) — out
  of scope by design, not just for now.

## Not yet built (roadmap, not a boundary)

- Curated dashboard views beyond the raw prioritization table (tier cards,
  drill-down, executive summary).
- AWS Lambda backend — current MVP runs the subprocess locally within
  Streamlit; a Lambda-based version is a possible later phase, not a rejected
  option.
- Optional LLM-generated executive summary.
