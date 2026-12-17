"""Star-schema loader for the Mindex data engineering challenge.

Builds and populates output/warehouse.db with:
- dim_date
- dim_store
- dim_product
- fact_sales

Uses the cleaned DataFrames from cleaner.py.
"""

import sqlite3
from pathlib import Path
import sys
import pandas as pd

# Allow running as a script from the project root or from src/
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cleaner import clean_all

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
DB_PATH = OUTPUT_DIR / "warehouse.db"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def build_dim_date(transactions: pd.DataFrame) -> pd.DataFrame:
    """Create a calendar dimension covering every date in the transaction window."""
    min_date = transactions["transaction_date"].min()
    max_date = transactions["transaction_date"].max()
    dates = pd.date_range(start=min_date, end=max_date, freq="D")

    dim = pd.DataFrame({"date": dates})
    dim["date_key"] = dim["date"].dt.strftime("%Y%m%d").astype(int)
    dim["year"] = dim["date"].dt.year
    dim["month"] = dim["date"].dt.month
    dim["month_name"] = dim["date"].dt.month_name()
    dim["day"] = dim["date"].dt.day
    dim["day_of_week"] = dim["date"].dt.day_name()
    dim["quarter"] = dim["date"].dt.quarter
    dim["is_weekend"] = dim["date"].dt.dayofweek.isin([5, 6])
    return dim


def build_dim_store(stores: pd.DataFrame) -> pd.DataFrame:
    """One row per store."""
    dim = stores.copy()
    dim["store_key"] = range(1, len(dim) + 1)
    # Reorder for readability
    cols = ["store_key", "store_id", "store_name", "city", "state", "zip_code", "region", "opened_date"]
    return dim[cols]


def build_dim_product(products: pd.DataFrame) -> pd.DataFrame:
    """One row per product (price conflict already resolved in cleaning)."""
    dim = products.copy()
    dim["product_key"] = range(1, len(dim) + 1)
    cols = ["product_key", "product_id", "product_name", "category", "unit_price", "supplier_id"]
    return dim[cols]


def build_fact_sales(
    transactions: pd.DataFrame,
    dim_store: pd.DataFrame,
    dim_product: pd.DataFrame,
    dim_date: pd.DataFrame,
) -> pd.DataFrame:
    """One row per (cleaned) transaction, with foreign keys to the dimensions.

    Returns are kept; net revenue calculations will use the signed total_amount.
    Guest transactions are kept (customer_id = 'GUEST').
    """
    fact = transactions.copy()

    # Surrogate keys
    fact = fact.merge(
        dim_store[["store_key", "store_id"]], on="store_id", how="left"
    )
    fact = fact.merge(
        dim_product[["product_key", "product_id"]], on="product_id", how="left"
    )

    # Dates are already clean datetime from the cleaner
    fact["date_key"] = fact["transaction_date"].dt.strftime("%Y%m%d").astype(int)

    # Keep only rows that successfully joined (should be all after cleaning)
    fact = fact.dropna(subset=["store_key", "product_key", "date_key"])

    fact["sales_key"] = range(1, len(fact) + 1)

    cols = [
        "sales_key",
        "transaction_id",
        "date_key",
        "store_key",
        "product_key",
        "customer_id",
        "quantity",
        "unit_price",
        "total_amount",
        "is_return",
    ]
    return fact[cols]


def load_warehouse() -> None:
    """Build all tables and write them to SQLite."""
    cleaned = clean_all()
    transactions = cleaned["transactions"]
    stores = cleaned["stores"]
    products = cleaned["products"]

    dim_date = build_dim_date(transactions)
    dim_store = build_dim_store(stores)
    dim_product = build_dim_product(products)
    fact_sales = build_fact_sales(transactions, dim_store, dim_product, dim_date)

    # Write to SQLite (replace if exists)
    # Use explicit commits for robustness on some filesystems
    conn = sqlite3.connect(DB_PATH)
    try:
        dim_date.to_sql("dim_date", conn, if_exists="replace", index=False)
        dim_store.to_sql("dim_store", conn, if_exists="replace", index=False)
        dim_product.to_sql("dim_product", conn, if_exists="replace", index=False)
        fact_sales.to_sql("fact_sales", conn, if_exists="replace", index=False)

        # Helpful indexes
        conn.execute("CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_sales(date_key)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_fact_store ON fact_sales(store_key)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_fact_product ON fact_sales(product_key)")
        conn.commit()
    finally:
        conn.close()

    print(f"Warehouse written to {DB_PATH}")
    print(f"  dim_date:    {len(dim_date)} rows")
    print(f"  dim_store:   {len(dim_store)} rows")
    print(f"  dim_product: {len(dim_product)} rows")
    print(f"  fact_sales:  {len(fact_sales)} rows")


if __name__ == "__main__":
    load_warehouse()
