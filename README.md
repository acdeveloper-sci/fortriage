# ForTriage

## Prioritized dashboard with AI Insights for legacy Fortran systems

![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-MVP-orange)
![Platform](https://img.shields.io/badge/platform-windows%20%7C%20linux%20%7C%20macos-lightgrey)

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://fortriage.streamlit.app)

---

# Understand legacy code. Prioritize risks. Make better modernization decisions.

Decades-old Fortran systems still power critical scientific, engineering, and industrial workloads.

The challenge is not only analyzing the code.

The real challenge is:

> **Knowing what to fix first, why it matters, and how it impacts the rest of the system.**

ForTriage combines:

* specialized Fortran static analysis,
* risk prioritization,
* interactive visualization,
* and conversational AI,

to transform complex legacy-system analysis into actionable modernization decisions.

---

# 🚀 Try it in 60 seconds

No installation required.

1. Open the live application.
2. Click **"Load sample fixtures"**.
3. Explore the highest-risk components.
4. Open **AI Insights**.
5. Ask:

> "Why should I fix this module first?"

Live demo:

[ForTriage Streamlit Demo](https://fortriage.streamlit.app)

---

# The problem

Legacy Fortran codebases are difficult to modernize because knowledge about the system is fragmented.

Static analysis tools can generate:

```
complexity reports
dependency graphs
clone reports
dead-code reports
coupling metrics
```

But engineers still need to answer:

* Which modules are the biggest risks?
* Where should modernization start?
* Which components require attention first?
* How can technical findings be explained to stakeholders?

ForTriage bridges the gap between **analysis data** and **engineering decisions**.

---

# From thousands of metrics to intelligent decisions

## Before ForTriage

Teams receive large collections of technical reports:

```
complexity.csv
dead_code.csv
clone_report.md
coupling_report.csv
dependency reports
hundreds of metrics
```

The information exists, but the decision process is difficult.

---

## After ForTriage

Engineers get a prioritized view, plus an AI-generated summary of what actually matters.

This is real output from ForTriage's own sample corpus (26 units, 8 files) — not a mockup:

```
Units analyzed: 26      Dead code units: 17
Legacy code (avg): 1.9%      Critical risk units: 0

Key Risks

• 17 units are flagged as unreachable, though this count should be
  verified against external entry points or standalone utility
  scripts before removal.
• The SHARED_DAT COMMON block creates medium coupling across 2
  units and 2 files, risking silent memory layout issues if
  modified independently.
• 6 clone pairs exist within the codebase, introducing maintenance
  overhead if duplicate logic diverges further.

Recommended Actions

1. Verify and purge confirmed unreachable units to clean up the
   analysis surface.
2. Extract the SHARED_DAT COMMON block variables into modern
   Fortran modules to eliminate implicit coupling.
3. Consolidate the duplicated code segments identified in the
   clone analysis into shared subroutines.
```

---

# 🤖 AI Insights: Converse with your legacy system analysis

Understanding legacy software requires more than dashboards.

AI Insights provides a conversational interface over the analysis results.

Ask questions like:

```
Why is this module classified as CRITICAL?

What should we refactor first?

Which components are migration blockers?

Explain this risk to a project manager.

Compare these two risky modules.
```

AI Insights combines:

* Forti4D technical analysis,
* ForTriage prioritization results,
* executive summaries,

to provide context-aware explanations.

It does not replace static analysis.

It makes complex findings understandable.

> AI-generated content — verify important findings against the
> underlying reports before making migration decisions. AI Insights
> and the chat run on Google's free-tier Gemini API; see
> **Privacy and Scope** below for what that means for your data.

---

# Why this is different

Many AI tools can explain code.

ForTriage focuses on a harder problem:

> **Understanding an entire legacy system and deciding where human effort should go first.**

The intelligence comes from combining:

```
Domain-specific analysis
          +
Risk prioritization
          +
Interactive exploration
          +
Conversational AI
```

---

# Features

## Risk Prioritization

Ranks Fortran units by modernization risk using multiple static-analysis signals.

---

## Interactive Dashboard

Explore the complete system through:

* sortable tables,
* filters,
* risk categories,
* visual relationships.

Risk levels:

```
CRITICAL
HIGH
MEDIUM
LOW
DEAD_CODE
```

---

## Technical Drill-down

Inspect individual components:

* complexity metrics,
* prioritization score,
* score breakdown,
* clone information,
* reachability data.

---

## Executive Understanding

Generate explanations useful for:

* software engineers,
* architects,
* technical leaders,
* modernization teams.

---

## AI Insights Conversational Assistant

A conversational AI layer over validated analysis results.

Move from:

> "I have thousands of metrics."

to:

> "I understand what needs attention and why."

---

# Screenshots

1. Overview risk dashboard

![Overview - Dashboard top view](docs/assets/ForTriage_Overview-top.png)

2. Unit drill-down analysis

![Drill-down top view](docs/assets/ForTriage_Drill-down-top.png)

3. Executive summary view

![Executive summary view](docs/assets/ForTriage_Executive-Summary.png)

4. AI Insights view

![AI Insights view](docs/assets/ForTriage_AI-Insights.png)

5. Report Explorer view

![Report explorer view](docs/assets/ForTriage_Report-Explorer.png)

---

# How it works

ForTriage is built on top of [Forti4D GitHub repository](https://github.com/acdeveloper-sci/forti4d).

The architecture separates responsibilities:

```
┌──────────────────┐
│ Legacy Fortran   │
│ Source Code      │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Forti4D         │
│ Static Analysis  │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ Reports & Metrics│
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  ForTriage       │
│ Dashboard        │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ AI Insights      │
│ Conversational AI│
└──────────────────┘
```

---

# Project Architecture

ForTriage and Forti4D are independent projects.

## Forti4D

[Forti4D GitHub repository](https://github.com/acdeveloper-sci/forti4d)

Responsible for:

* Fortran parsing,
* static analysis,
* metrics calculation,
* risk scoring,
* technical reports.

---

## ForTriage

This repository provides:

* interactive visualization,
* analysis exploration,
* executive views,
* AI-powered explanations.

ForTriage does not modify:

* Fortran source code,
* analysis engine logic.

**Scope boundaries — ForTriage intentionally does not:**

* modify Fortran source code or Forti4D itself — both are consumed as-is, never edited,
* persist anything between sessions — each run is isolated and ephemeral,
* expose Forti4D's per-file diagnostic dumps (`audit/`, `blocks/`) — only curated, corpus-level reports are surfaced.

---

# Demo Experience

The complete workflow:

```
1. Upload a Fortran project

          ↓

2. Run analysis

          ↓

3. Discover highest-risk components

          ↓

4. Explore technical details

          ↓

5. Ask AI Insights questions

          ↓

6. Make modernization decisions
```

---

# Technology Stack

* [Forti4D GitHub repository](https://github.com/acdeveloper-sci/forti4d) — Fortran static analysis engine
* [Streamlit official website](https://streamlit.io) — interactive dashboard
* [Altair documentation](https://altair-viz.github.io/) — visualization
* [Google AI developer platform](https://ai.google.dev/) — Gemini AI integration
* [uv documentation](https://docs.astral.sh/uv/) — dependency management

---

# Privacy and Scope

ForTriage intentionally:

* does not modify source code,
* does not permanently store projects,
* does not require a database,
* keeps each analysis session isolated.

AI Insights operates on analysis context and generated reports — never raw source code.

**About AI Insights and data:** when you run an analysis or use the AI
Insights chat, aggregated metrics about your code (not the source code
itself) are sent to Google's free-tier Gemini API, which may use
submitted content to improve its products. If your codebase is
confidential, review [Google's data terms](https://ai.google.dev/gemini-api/terms)
before using AI Insights — the rest of the dashboard (Overview,
Drill-down, Executive Summary, Report Explorer) never sends anything
to a third party and works fully offline from any external service.

---

# Quick Start

Requirements:

* Python 3.10+
* [uv Python package manager](https://docs.astral.sh/uv/)

Install:

```bash
git clone https://github.com/acdeveloper-sci/fortriage.git

cd fortriage

uv sync
```

Run:

```bash
uv run streamlit run streamlit_app.py
```

---

# AI Insights Setup

Optional.

Create:

```
.streamlit/secrets.toml
```

Add:

```toml
GEMINI_API_KEY = "your-api-key-here"
```

The dashboard works without AI enabled.

---

# Roadmap

* [x] Interactive risk dashboard
* [x] Fortran analysis integration
* [x] Executive summaries
* [x] AI Insights summaries
* [x] AI Insights conversational assistant
* [ ] Cloud-based analysis pipeline backend

---

# License

MIT License - see [LICENSE](LICENSE).
---

# Author

Adolfo J. Cardozo S.

[Adolfo J. Cardozo S.](https://acscicomp.com)

[acardozos@acscicomp.com](mailto:acardozos@acscicomp.com)

---

Built with [Kiro official website](https://kiro.dev)
