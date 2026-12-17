"""pytest tests for the Mindex data engineering challenge.

Covers:
- Profiling function (including edge cases)
- Cleaning transformations
- Analytics (controlled fixture → SQLite → known result)

Run from the project root:
    python -m pytest src/test_pipeline.py -v
"""

import sys
from pathlib import Path

import pandas as pd
import pytest
import sqlite3

# Ensure src/ is on the path whether the test file lives in src/ or tests/
_THIS_FILE = Path(__file__).resolve()
if _THIS_FILE.parent.name == "src":
    _SRC_DIR = _THIS_FILE.parent
else:
    # test file is in tests/ (or similar); project root is one level up
    _SRC_DIR = _THIS_FILE.parent.parent / "src"

sys.path.insert(0, str(_SRC_DIR))

from pipeline import profile
from cleaner import clean_transactions, clean_stores, clean_products
from analytics import sql_top5_stores_net_revenue_last_30_days


# ---------------------------------------------------------------------------
# Profiling tests
# ---------------------------------------------------------------------------

def test_profile_basic():
    """Profiler returns expected structure and counts on a normal DataFrame."""
    df = pd.DataFrame({
        "id": [1, 2, 2, 4],
        "amount": [10.0, 0.0, -5.0, None],
        "transaction_date": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"],
    })
    result = profile(df, "test")

    assert result["name"] == "test"
    assert result["row_count"] == 4
    assert result["column_count"] == 3
    assert result["duplicate_row_count"] == 0
    assert result["columns"]["amount"]["null_count"] == 1
    assert result["columns"]["amount"]["zero_count"] == 1
    assert result["columns"]["amount"]["negative_count"] == 1
    assert result["columns"]["amount"]["min"] == -5.0
    assert "min_date" in result["columns"]["transaction_date"]


def test_profile_empty_dataframe():
    """Edge case: empty DataFrame should not raise and should report zeros."""
    df = pd.DataFrame(columns=["a", "b"])
    result = profile(df, "empty")

    assert result["row_count"] == 0
    assert result["column_count"] == 2
    assert result["duplicate_row_count"] == 0
    assert result["columns"]["a"]["null_count"] == 0
    assert result["columns"]["a"]["null_pct"] == 0.0


def test_profile_all_null_column():
    """Edge case: column that is entirely null."""
    df = pd.DataFrame({
        "good": [1, 2, 3],
        "all_null": [None, None, None],
    })
    result = profile(df, "nulls")

    assert result["columns"]["all_null"]["null_count"] == 3
    assert result["columns"]["all_null"]["null_pct"] == 100.0
    assert result["columns"]["all_null"].get("min") is None


# ---------------------------------------------------------------------------
# Cleaning tests
# ---------------------------------------------------------------------------

def test_clean_transactions_strips_currency_and_flags_returns():
    """Cleaning strips $ and correctly flags negative amounts as returns."""
    raw = pd.DataFrame({
        "transaction_id": ["T1", "T2", "T3"],
        "transaction_date": ["2026-05-01", "2026-05-02", "2026-05-03"],
        "store_id": ["S1", "S1", "S1"],
        "product_id": ["P1", "P1", "P1"],
        "customer_id": ["C1", None, "C2"],
        "quantity": [2, -1, 1],
        "unit_price": [10.0, 10.0, 10.0],
        "total_amount": ["$20.00", "-10.00", "10"],
    })
    clean = clean_transactions(raw)

    assert clean["total_amount"].tolist() == [20.0, -10.0, 10.0]
    assert clean["is_return"].tolist() == [False, True, False]
    assert clean["customer_id"].tolist() == ["C1", "GUEST", "C2"]
    assert clean["transaction_date"].dtype == "datetime64[ns]"


def test_clean_transactions_drops_exact_duplicate_ids():
    """Exact duplicate transaction_ids are reduced to a single row."""
    raw = pd.DataFrame({
        "transaction_id": ["T1", "T1", "T2"],
        "transaction_date": ["2026-05-01", "2026-05-01", "2026-05-02"],
        "store_id": ["S1", "S1", "S1"],
        "product_id": ["P1", "P1", "P1"],
        "customer_id": ["C1", "C1", "C2"],
        "quantity": [1, 1, 2],
        "unit_price": [5.0, 5.0, 5.0],
        "total_amount": [5.0, 5.0, 10.0],
    })
    clean = clean_transactions(raw)

    assert len(clean) == 2
    assert clean["transaction_id"].tolist() == ["T1", "T2"]


def test_clean_stores_deduplicates_and_fills_region():
    """Duplicate store_id is removed and missing region is filled."""
    raw = pd.DataFrame({
        "store_id": ["S1", "S1", "S2"],
        "store_name": ["Store One", "Store One Alt", "Store Two"],
        "city": ["A", "A", "B"],
        "state": ["NY", "NY", "CA"],
        "zip_code": [10001, 10001, 90001],
        "region": ["Northeast", "Northeast", None],
        "opened_date": ["2020-01-01", "2020-01-01", "2021-01-01"],
    })
    clean = clean_stores(raw)

    assert len(clean) == 2
    assert clean["store_id"].tolist() == ["S1", "S2"]
    assert clean.loc[clean["store_id"] == "S2", "region"].iloc[0] == "Unknown"


def test_clean_products_keeps_higher_price_on_conflict():
    """When a product_id has two prices, the higher one is kept."""
    raw = pd.DataFrame({
        "product_id": ["P1", "P1", "P2"],
        "product_name": ["Prod1", "Prod1", "Prod2"],
        "category": ["Cat", "Cat", None],
        "unit_price": [10.0, 15.0, 20.0],
        "supplier_id": ["SUP1", "SUP1", "SUP2"],
    })
    clean = clean_products(raw)

    assert len(clean) == 2
    p1 = clean[clean["product_id"] == "P1"].iloc[0]
    assert p1["unit_price"] == 15.0
    assert clean.loc[clean["product_id"] == "P2", "category"].iloc[0] == "Unknown"


# ---------------------------------------------------------------------------
# Analytics test (controlled fixture)
# ---------------------------------------------------------------------------

def test_analytics_top_stores_on_fixture(tmp_path):
    """Load a small controlled fixture into SQLite and validate a known query result.

    Inserts known dimension and fact rows, then runs the top-stores query
    and asserts the exact ranking and net-revenue amounts.
    """
    db_path = tmp_path / "fixture.db"
    conn = sqlite3.connect(db_path)

    # Create tables and insert controlled fixture data with explicit SQL
    conn.executescript("""
        CREATE TABLE dim_date (
            date_key INTEGER,
            date TEXT,
            year INTEGER,
            month INTEGER
        );
        INSERT INTO dim_date VALUES
            (20260510, '2026-05-10', 2026, 5),
            (20260520, '2026-05-20', 2026, 5),
            (20260601, '2026-06-01', 2026, 6);

        CREATE TABLE dim_store (
            store_key INTEGER,
            store_id TEXT,
            store_name TEXT,
            region TEXT
        );
        INSERT INTO dim_store VALUES
            (1, 'S1', 'Alpha', 'North'),
            (2, 'S2', 'Beta', 'South');

        CREATE TABLE fact_sales (
            sales_key INTEGER,
            transaction_id TEXT,
            date_key INTEGER,
            store_key INTEGER,
            product_key INTEGER,
            customer_id TEXT,
            quantity INTEGER,
            unit_price REAL,
            total_amount REAL,
            is_return INTEGER
        );
        -- S1: 100 + 50 = 150; S2: 80
        -- All dates fall inside the 30-day window ending 2026-06-01
        INSERT INTO fact_sales VALUES
            (1, 'T1', 20260510, 1, 1, 'C1', 1, 100.0, 100.0, 0),
            (2, 'T2', 20260520, 1, 1, 'C1', 1, 50.0, 50.0, 0),
            (3, 'T3', 20260601, 2, 1, 'C2', 1, 80.0, 80.0, 0);
    """)
    conn.commit()

    result = sql_top5_stores_net_revenue_last_30_days(conn)
    conn.close()

    # Known expected result from the fixture
    assert len(result) == 2
    assert result[0]["store_id"] == "S1"
    assert result[0]["net_revenue"] == 150.0
    assert result[1]["store_id"] == "S2"
    assert result[1]["net_revenue"] == 80.0
