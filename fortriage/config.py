"""Application-wide constants and configuration for ForTriage."""

# ── Forti4D pipeline invocation settings ─────────────────────────────────────

FORTI4D_COMMAND: str = "forti4d"
"""Console entry-point installed by the forti4d package."""

FORTI4D_FLAGS: list[str] = ["--skip", "visual_graph", "--quiet"]
"""Default CLI flags passed to every pipeline run."""

# ── Expected output filenames produced by the pipeline ───────────────────────

REPORT_PRIORITIZATION: str = "report_prioritization.csv"
REPORT_CONSOLIDATED: str = "report_consolidated.csv"
PROJECT_SUMMARY: str = "PROJECT_SUMMARY.md"

# ── Upload constraints ───────────────────────────────────────────────────────

ALLOWED_EXTENSIONS: set[str] = {".f", ".f90", ".f95", ".for", ".fpp"}
"""Fortran source file extensions accepted for upload."""

MAX_UPLOAD_SIZE_MB: int = 50
"""Maximum total upload size in megabytes."""
