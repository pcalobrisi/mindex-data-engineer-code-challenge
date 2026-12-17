"""Minimal pipeline for the Mindex data engineering challenge.

Run from the project root (the folder containing this src/ directory):
    python src/pipeline.py

Currently implements Part 1: profiling the three raw source files
and writing output/profiling_report.json.
"""

from pathlib import Path
import json
import pandas as pd

# Project root is the parent of the src/ directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def profile(df: pd.DataFrame, name: str) -> dict:
    """Return a quality summary for a DataFrame.

    Includes the minimum required statistics from the challenge README.
    """
    summary = {
        "name": name,
        "row_count": len(df),
        "column_count": len(df.columns),
        "columns": {},
        "duplicate_row_count": int(df.duplicated().sum()),
    }

    for col in df.columns:
        col_summary = {
            "null_count": int(df[col].isna().sum()),
            "null_pct": float(df[col].isna().mean() * 100) if len(df) else 0.0,
        }

        # Numeric stats
        if pd.api.types.is_numeric_dtype(df[col]):
            numeric = pd.to_numeric(df[col], errors="coerce")
            col_summary.update({
                "min": float(numeric.min()) if numeric.notna().any() else None,
                "max": float(numeric.max()) if numeric.notna().any() else None,
                "mean": float(numeric.mean()) if numeric.notna().any() else None,
                "zero_count": int((numeric == 0).sum()),
                "negative_count": int((numeric < 0).sum()),
            })

        # Date-like columns (only attempt parse on columns whose name suggests dates)
        if "date" in col.lower():
            parsed = pd.to_datetime(df[col], errors="coerce")
            if parsed.notna().any():
                today = pd.Timestamp.today().normalize()
                col_summary.update({
                    "min_date": parsed.min().isoformat() if parsed.notna().any() else None,
                    "max_date": parsed.max().isoformat() if parsed.notna().any() else None,
                    "future_date_count": int((parsed > today).sum()),
                })

        summary["columns"][col] = col_summary

    return summary


def main():
    """Load the three raw CSVs, profile them, and save the combined report."""
    sources = {
        "transactions": RAW_DIR / "transactions.csv",
        "stores": RAW_DIR / "stores.csv",
        "products": RAW_DIR / "products.csv",
    }

    report = {}
    for name, path in sources.items():
        if not path.exists():
            raise FileNotFoundError(f"Missing source file: {path}")
        df = pd.read_csv(path)
        report[name] = profile(df, name)

    out_path = OUTPUT_DIR / "profiling_report.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)

    print(f"Profiling complete. Report written to {out_path}")
    print(f"Files profiled: {', '.join(report.keys())}")


if __name__ == "__main__":
    main()
