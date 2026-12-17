"""Pandas cross-check implementations for the five analytics questions.

These mirror the SQL queries in analytics.py and can be used to verify
that both approaches produce the same results.

Run after the warehouse has been built:
    python src/analytics_verify.py
"""

import sqlite3
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "output" / "warehouse.db"


def get_connection():
    return sqlite3.connect(DB_PATH)


def _load_frames(conn) -> dict[str, pd.DataFrame]:
    return {
        "fact": pd.read_sql("SELECT * FROM fact_sales", conn),
        "store": pd.read_sql("SELECT * FROM dim_store", conn),
        "product": pd.read_sql("SELECT * FROM dim_product", conn),
        "date": pd.read_sql("SELECT * FROM dim_date", conn),
    }


def pandas_top5_stores_net_revenue_last_30_days(frames) -> pd.DataFrame:
    fact, store, date = frames["fact"], frames["store"], frames["date"]
    max_date = pd.to_datetime(date["date"]).max()
    window_start = max_date - pd.Timedelta(days=30)

    merged = fact.merge(store, on="store_key").merge(date, on="date_key")
    merged["date"] = pd.to_datetime(merged["date"])
    window = merged[(merged["date"] >= window_start) & (merged["date"] <= max_date)]

    result = (
        window.groupby(["store_id", "store_name", "region"], as_index=False)
              ["total_amount"].sum()
              .rename(columns={"total_amount": "net_revenue"})
              .sort_values("net_revenue", ascending=False)
              .head(5)
    )
    result["net_revenue"] = result["net_revenue"].round(2)
    return result


def pandas_mom_revenue_change_by_category(frames) -> pd.DataFrame:
    fact, product, date = frames["fact"], frames["product"], frames["date"]
    merged = fact.merge(product, on="product_key").merge(date, on="date_key")

    monthly = (
        merged.groupby(["category", "year", "month"], as_index=False)
              ["total_amount"].sum()
              .rename(columns={"total_amount": "revenue"})
    )
    monthly = monthly.sort_values(["category", "year", "month"])
    monthly["prev_revenue"] = monthly.groupby("category")["revenue"].shift(1)
    monthly["mom_change_pct"] = (
        (monthly["revenue"] - monthly["prev_revenue"]) * 100.0 / monthly["prev_revenue"]
    ).round(2)
    monthly["revenue"] = monthly["revenue"].round(2)
    monthly["prev_revenue"] = monthly["prev_revenue"].round(2)
    return monthly


def pandas_return_rate_by_store(frames) -> pd.DataFrame:
    fact, store = frames["fact"], frames["store"]
    merged = fact.merge(store, on="store_key")
    result = (
        merged.groupby(["store_id", "store_name"], as_index=False)
              .agg(
                  total_transactions=("transaction_id", "count"),
                  return_transactions=("is_return", "sum"),
              )
    )
    result["return_rate_pct"] = (
        result["return_transactions"] * 100.0 / result["total_transactions"]
    ).round(2)
    result["flag_high_return_rate"] = (result["return_rate_pct"] > 10).astype(int)
    return result.sort_values("return_rate_pct", ascending=False)


def pandas_avg_transaction_value_by_region(frames) -> pd.DataFrame:
    fact, store = frames["fact"], frames["store"]
    merged = fact.merge(store, on="store_key")
    non_returns = merged[merged["is_return"] == 0]
    result = (
        non_returns.groupby("region", as_index=False)
                   .agg(
                       avg_transaction_value=("total_amount", "mean"),
                       transaction_count=("transaction_id", "count"),
                   )
    )
    result["avg_transaction_value"] = result["avg_transaction_value"].round(2)
    return result.sort_values("avg_transaction_value", ascending=False)


def pandas_top10_customers_by_lifetime_spend(frames) -> pd.DataFrame:
    fact = frames["fact"]
    non_guest = fact[fact["customer_id"] != "GUEST"]
    result = (
        non_guest.groupby("customer_id", as_index=False)
                 .agg(
                     lifetime_spend=("total_amount", "sum"),
                     transaction_count=("transaction_id", "count"),
                     average_order_value=("total_amount", "mean"),
                 )
    )
    result["lifetime_spend"] = result["lifetime_spend"].round(2)
    result["average_order_value"] = result["average_order_value"].round(2)
    return result.sort_values("lifetime_spend", ascending=False).head(10)


def run_all() -> dict[str, pd.DataFrame]:
    with get_connection() as conn:
        frames = _load_frames(conn)
    return {
        "top_5_stores_net_revenue_last_30_days": pandas_top5_stores_net_revenue_last_30_days(frames),
        "mom_revenue_change_by_category": pandas_mom_revenue_change_by_category(frames),
        "return_rate_by_store": pandas_return_rate_by_store(frames),
        "avg_transaction_value_by_region": pandas_avg_transaction_value_by_region(frames),
        "top_10_customers_by_lifetime_spend": pandas_top10_customers_by_lifetime_spend(frames),
    }


if __name__ == "__main__":
    results = run_all()
    for name, df in results.items():
        print(f"\n=== {name} ===")
        print(df.to_string(index=False))
