"""Cleaning pipeline for the Mindex data engineering challenge.

Produces clean, validated DataFrames ready for warehouse loading.
Every issue addressed here is also documented in the README quality table.
"""

import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def load_raw() -> dict[str, pd.DataFrame]:
    """Load the three raw source files."""
    return {
        "transactions": pd.read_csv(RAW_DIR / "transactions.csv"),
        "stores": pd.read_csv(RAW_DIR / "stores.csv"),
        "products": pd.read_csv(RAW_DIR / "products.csv"),
    }


def _parse_mixed_dates(series: pd.Series) -> pd.Series:
    """Parse a series that may contain YYYY-MM-DD, MM/DD/YYYY, or DD-MM-YYYY.

    Tries explicit formats in order and falls back to pandas inference.
    Returns a datetime64 series (NaT only for truly unparseable values).
    """
    formats = [
        "%Y-%m-%d",   # 2026-05-30
        "%m/%d/%Y",   # 03/19/2026
        "%d-%m-%Y",   # 24-03-2026
        "%d/%m/%Y",   # 24/03/2026
        "%m-%d-%Y",   # 03-19-2026
    ]
    result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    remaining = series.notna()

    for fmt in formats:
        if not remaining.any():
            break
        parsed = pd.to_datetime(series[remaining], format=fmt, errors="coerce")
        success = parsed.notna()
        result.loc[parsed.index[success]] = parsed[success]
        remaining = result.isna() & series.notna()

    # Final fallback for any stragglers
    if remaining.any():
        fallback = pd.to_datetime(series[remaining], errors="coerce")
        result.loc[fallback.index] = fallback

    return result


def clean_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the transactions file.

    Decisions implemented:
    - Strip currency symbols and coerce total_amount / unit_price to numeric
    - Keep negative quantity/total rows (returns) and add an is_return flag
    - Keep rows with missing customer_id (guest checkouts)
    - Drop exact duplicate transaction_id rows, keeping the first occurrence
    - Parse mixed date formats into a proper datetime column
    """
    df = df.copy()

    # Clean currency symbols and force numeric
    for col in ("unit_price", "total_amount"):
        df[col] = (
            df[col]
            .astype(str)
            .str.replace(r"[\$,]", "", regex=True)
            .pipe(pd.to_numeric, errors="coerce")
        )

    # Flag returns (negative quantity or total)
    df["is_return"] = (df["quantity"] < 0) | (df["total_amount"] < 0)

    # Parse mixed date formats into a proper datetime column
    df["transaction_date"] = _parse_mixed_dates(df["transaction_date"])

    # Drop exact duplicate transaction_ids (keep first)
    df = df.drop_duplicates(subset=["transaction_id"], keep="first")

    # Standardize missing customer_id as explicit guest marker
    df["customer_id"] = df["customer_id"].fillna("GUEST")

    return df.reset_index(drop=True)


def clean_stores(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the stores dimension.

    Decisions implemented:
    - Deduplicate store_id (S007 appears twice with slightly different names);
      keep the first occurrence
    - Fill missing region with 'Unknown'
    """
    df = df.copy()

    # Deduplicate on store_id, keep first
    df = df.drop_duplicates(subset=["store_id"], keep="first")

    # Fill missing region
    df["region"] = df["region"].fillna("Unknown")

    # Ensure opened_date is datetime
    df["opened_date"] = pd.to_datetime(df["opened_date"], errors="coerce")

    return df.reset_index(drop=True)


def clean_products(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the products dimension.

    Decisions implemented:
    - Deduplicate product_id; when prices differ (P005), keep the higher price
      and record the conflict (modeling decision deferred to loader)
    - Fill missing category with 'Unknown'
    """
    df = df.copy()

    # For products with conflicting prices, keep the row with the max unit_price
    df = (
        df.sort_values("unit_price", ascending=False)
        .drop_duplicates(subset=["product_id"], keep="first")
        .sort_index()
    )

    df["category"] = df["category"].fillna("Unknown")

    return df.reset_index(drop=True)


def clean_all() -> dict[str, pd.DataFrame]:
    """Load and clean all three source files. Returns clean DataFrames."""
    raw = load_raw()
    return {
        "transactions": clean_transactions(raw["transactions"]),
        "stores": clean_stores(raw["stores"]),
        "products": clean_products(raw["products"]),
    }


if __name__ == "__main__":
    # Quick smoke test when run directly
    cleaned = clean_all()
    for name, df in cleaned.items():
        print(f"{name}: {len(df)} rows, {len(df.columns)} cols")
        print(df.head(2))
        print("---")
    t = cleaned["transactions"]
    s = cleaned["stores"]
    p = cleaned["products"]
    print(f"Null dates after cleaning: {t['transaction_date'].isna().sum()}")
    print(f"Date range: {t['transaction_date'].min()} to {t['transaction_date'].max()}")

    # Rows that will survive the loader's dimension joins
    valid_store = t["store_id"].isin(s["store_id"])
    valid_product = t["product_id"].isin(p["product_id"])
    will_load = (valid_store & valid_product).sum()
    orphan_count = len(t) - will_load
    print(f"Rows with valid store + product keys (will load to fact_sales): {will_load}")
    print(f"Orphan-key rows excluded by loader: {orphan_count}")
