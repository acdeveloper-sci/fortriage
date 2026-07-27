"""Application-wide constants and configuration for ForTriage."""

import os
from pathlib import Path

# ── Forti4D pipeline invocation settings ─────────────────────────────────────

FORTI4D_COMMAND: str = "forti4d"
"""Console entry-point installed by the forti4d package."""

FORTI4D_FLAGS: list[str] = ["--skip", "visual_graph", "--quiet"]
"""Default CLI flags passed to every pipeline run."""

STDERR_TAIL_LINES: int = 20
"""Number of trailing stderr lines kept in a `PipelineError` message when
forti4d exits with a non-zero code. The full raw stderr is often long and
mostly irrelevant to the actual failure; only the tail tends to carry the
actual error, similar to how `tail -n` is used to inspect long logs.
"""

# ── Expected output filenames produced by the pipeline ───────────────────────

REPORT_PRIORITIZATION: str = "report_prioritization.csv"
REPORT_CONSOLIDATED: str = "report_consolidated.csv"
PROJECT_SUMMARY: str = "PROJECT_SUMMARY.md"

# ── Upload constraints ───────────────────────────────────────────────────────

ALLOWED_EXTENSIONS: set[str] = {".f", ".f90", ".f95", ".for", ".fpp"}
"""Fortran source file extensions accepted for upload."""

MAX_UPLOAD_SIZE_MB: int = 50
"""Maximum total upload size in megabytes."""

# ── Additional pipeline output filenames (curated views) ─────────────────────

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

# ── Sample fixtures corpus (one-click "Load sample fixtures" button) ────────

SAMPLE_FIXTURES_ZIP: Path = (
    Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "fixtures.zip"
)
"""Path to the committed sample-fixtures zip, fed through the existing zip
upload path (extract_zip_entries / merge_upload_sources) by the "Load
sample fixtures" button. Same small corpus used by Forti4D's own test
suite, kept in the repo purely as a demo/onboarding aid.
"""

# ── Corpus-level warning thresholds ──────────────────────────────────────────

LARGE_CORPUS_WARNING_THRESHOLD_MB: int = 6
"""Total staged corpus size (in MB) above which a non-blocking "large
corpus" warning is shown before "Run analysis" is clicked. Purely
advisory — does not disable the button or alter the analysis in any way.
"""

# ── Tier / status color mapping (shared across charts, badges, cards) ────────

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

# ── AI Insights: model, prompts, and thresholds ──────────────────────────────

PROMPTS_DIR: Path = Path(
    os.environ.get(
        "FORTRIAGE_PROMPTS_DIR",
        str(Path(__file__).resolve().parent.parent / "prompts"),
    )
)
"""Root directory for externally-authored LLM prompt resources. Overridable
via env var, mirroring the FORT_SRC/FORT_OUT pattern in pipeline.py."""

AI_INSIGHTS_MODEL: str = "gemini-3.5-flash-lite"
"""Gemini model ID for structured insights generation and chat. Gemini 2.0
Flash/Flash-Lite were shut down June 1, 2026 — gemini-3.5-flash-lite is the
current GA (production-ready), free-tier Flash-Lite model as of this
design's writing (verified against ai.google.dev/gemini-api/docs/models and
/pricing). Revisit if Google deprecates this model in turn."""

AI_INSIGHTS_TIMEOUT_SECONDS: float = 30.0
"""Per-request timeout (in seconds) passed to the Gemini SDK's
`http_options.timeout` for both insights generation and chat calls."""

AI_INSIGHTS_CHAT_ENABLED: bool = False
"""Hard-off switch for the chat sub-feature. The chat port/adapter is fully
implemented; only this flag (and the render() guard reading it) keeps it
out of the UI for this spec."""

AI_INSIGHTS_CORE_KNOT_TOP_N: int = 5
"""Maximum number of core-knot candidates (high CC x high Fan_In) included
in the risk data sent to the LLM."""

AI_INSIGHTS_CORE_KNOT_MIN_CC: int = 11
"""Minimum cyclomatic complexity a unit must have to qualify as a core-knot
candidate."""

AI_INSIGHTS_CORE_KNOT_MIN_FAN_IN: int = 5
"""Minimum fan-in a unit must have to qualify as a core-knot candidate."""

AI_INSIGHTS_COMMON_COUPLING_TOP_N: int = 3
"""Maximum number of common-block coupling entries included in the risk
data sent to the LLM, ranked by risk level then unit count."""

AI_INSIGHTS_CHAT_TOP_UNITS: int = 15
"""Maximum number of top-scoring units (by Score) included in the chat
context's drilldown summary."""
