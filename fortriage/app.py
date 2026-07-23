"""Streamlit application entry point for ForTriage.

This module wires together the UI and the pipeline interface.
For this initial version it provides a minimal flow:
1. User uploads Fortran source files.
2. Pipeline runs and produces reports.
3. The raw ``report_prioritization.csv`` is displayed as a table.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from fortriage.config import ALLOWED_EXTENSIONS
from fortriage.pipeline import PipelineError, run_pipeline


def main() -> None:
    """Application main — called by the top-level ``streamlit_app.py`` runner."""
    st.set_page_config(page_title="ForTriage", layout="wide")
    st.title("ForTriage — Fortran Legacy Code Triage")

    uploaded_files = st.file_uploader(
        "Upload Fortran source files",
        type=[ext.lstrip(".") for ext in ALLOWED_EXTENSIONS],
        accept_multiple_files=True,
    )

    if not uploaded_files:
        st.info("Upload one or more Fortran source files to begin analysis.")
        return

    if st.button("Run analysis"):
        _execute_analysis(uploaded_files)


# ── Private helpers ──────────────────────────────────────────────────────────


def _execute_analysis(uploaded_files: list) -> None:
    """Persist uploads to a temp dir, invoke the pipeline, and display results."""
    with tempfile.TemporaryDirectory(prefix="fortriage_upload_") as upload_dir:
        upload_path = Path(upload_dir)

        for uf in uploaded_files:
            dest = upload_path / uf.name
            dest.write_bytes(uf.getbuffer())

        with st.spinner("Running Forti4D pipeline…"):
            try:
                result = run_pipeline(upload_path)
            except PipelineError as exc:
                st.error(f"Pipeline failed:\n```\n{exc}\n```")
                return
            except FileNotFoundError as exc:
                st.error(f"Missing expected output: {exc}")
                return

    # ── Display raw prioritization report ────────────────────────────────
    st.subheader("Prioritization Report (raw)")
    st.dataframe(result.prioritization, use_container_width=True)


if __name__ == "__main__":
    main()
