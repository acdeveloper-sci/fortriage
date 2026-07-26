"""Application-wide constants and configuration for ForTriage."""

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
