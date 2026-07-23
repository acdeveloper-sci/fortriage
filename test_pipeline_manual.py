"""Quick manual test: invoke run_pipeline() against fixtures directory."""

from pathlib import Path

from fortriage.pipeline import run_pipeline

FIXTURES = Path(r"C:\Users\Adolfo\Documents\codigofacilito\kiro\fixtures")

if __name__ == "__main__":
    print(f"Running pipeline on: {FIXTURES}")
    result = run_pipeline(FIXTURES)
    print("\n=== Prioritization Report (first 10 rows) ===")
    print(result.prioritization.head(10).to_string())
    print(f"\n[Total rows: {len(result.prioritization)}]")
    print("\n=== Project Summary (first 500 chars) ===")
    print(result.project_summary[:500])
    print("\nDone.")
