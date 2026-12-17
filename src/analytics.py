"""Analytics for the Mindex data engineering challenge.

Official path: SQL via sqlite3. Writes output/analytics.json.

Pandas cross-checks live in analytics_verify.py.
"""

import json
import sqlite3
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "output" / "warehouse.db"
OUTPUT_PATH = PROJECT_ROOT / "output" / "analytics.json"


def get_connection():
    return sqlite3.connect(DB_PATH)


def sql_top5_stores_net_revenue_last_30_days(conn) -> list[dict]:
    """Top 5 stores by net revenue in the most recent 30-day window of data.
    Returns reduce revenue (signed total_amount).
    Window is relative to the max date in the dataset, not the system clock.
    """
    query = """
    WITH bounds AS (
        SELECT MAX(date) AS max_date,
               DATE(MAX(date), '-30 days') AS window_start
        FROM dim_date
    )
    SELECT
        s.store_id,
        s.store_name,
        s.region,
        ROUND(SUM(f.total_amount), 2) AS net_revenue
    FROM fact_sales f
    JOIN dim_store s ON f.store_key = s.store_key
    JOIN dim_date d ON f.date_key = d.date_key
    JOIN bounds b ON d.date >= b.window_start AND d.date <= b.max_date
    GROUP BY s.store_id, s.store_name, s.region
    ORDER BY net_revenue DESC
    LIMIT 5
    """
    return pd.read_sql(query, conn).to_dict(orient="records")


def sql_mom_revenue_change_by_category(conn) -> list[dict]:
    """Month-over-month revenue change (%) by product category."""
    query = """
    WITH monthly AS (
        SELECT
            p.category,
            d.year,
            d.month,
            SUM(f.total_amount) AS revenue
        FROM fact_sales f
        JOIN dim_product p ON f.product_key = p.product_key
        JOIN dim_date d ON f.date_key = d.date_key
        GROUP BY p.category, d.year, d.month
    ),
    with_lag AS (
        SELECT
            category,
            year,
            month,
            revenue,
            LAG(revenue) OVER (PARTITION BY category ORDER BY year, month) AS prev_revenue
        FROM monthly
    )
    SELECT
        category,
        year,
        month,
        ROUND(revenue, 2) AS revenue,
        ROUND(prev_revenue, 2) AS prev_revenue,
        ROUND(
            CASE
                WHEN prev_revenue IS NULL OR prev_revenue = 0 THEN NULL
                ELSE (revenue - prev_revenue) * 100.0 / prev_revenue
            END, 2
        ) AS mom_change_pct
    FROM with_lag
    ORDER BY category, year, month
    """
    return pd.read_sql(query, conn).to_dict(orient="records")


def sql_return_rate_by_store(conn) -> list[dict]:
    """Return rate by store (return transactions / total transactions).
    Flag stores where return rate > 10%.
    """
    query = """
    SELECT
        s.store_id,
        s.store_name,
        COUNT(*) AS total_transactions,
        SUM(CASE WHEN f.is_return = 1 THEN 1 ELSE 0 END) AS return_transactions,
        ROUND(
            SUM(CASE WHEN f.is_return = 1 THEN 1 ELSE 0 END) * 100.0 / COUNT(*),
            2
        ) AS return_rate_pct,
        CASE
            WHEN SUM(CASE WHEN f.is_return = 1 THEN 1 ELSE 0 END) * 1.0 / COUNT(*) > 0.10
            THEN 1 ELSE 0
        END AS flag_high_return_rate
    FROM fact_sales f
    JOIN dim_store s ON f.store_key = s.store_key
    GROUP BY s.store_id, s.store_name
    ORDER BY return_rate_pct DESC
    """
    return pd.read_sql(query, conn).to_dict(orient="records")


def sql_avg_transaction_value_by_region(conn) -> list[dict]:
    """Average transaction value by region (exclude return transactions)."""
    query = """
    SELECT
        s.region,
        ROUND(AVG(f.total_amount), 2) AS avg_transaction_value,
        COUNT(*) AS transaction_count
    FROM fact_sales f
    JOIN dim_store s ON f.store_key = s.store_key
    WHERE f.is_return = 0
    GROUP BY s.region
    ORDER BY avg_transaction_value DESC
    """
    return pd.read_sql(query, conn).to_dict(orient="records")


def sql_top10_customers_by_lifetime_spend(conn) -> list[dict]:
    """Top 10 customers by lifetime spend.
    Exclude guest/anonymous. Include transaction count and average order value.
    """
    query = """
    SELECT
        f.customer_id,
        ROUND(SUM(f.total_amount), 2) AS lifetime_spend,
        COUNT(*) AS transaction_count,
        ROUND(AVG(f.total_amount), 2) AS average_order_value
    FROM fact_sales f
    WHERE f.customer_id != 'GUEST'
    GROUP BY f.customer_id
    ORDER BY lifetime_spend DESC
    LIMIT 10
    """
    return pd.read_sql(query, conn).to_dict(orient="records")


def run_sql_analytics() -> dict:
    """Run all five SQL queries and return a single results dict."""
    with get_connection() as conn:
        return {
            "top_5_stores_net_revenue_last_30_days": sql_top5_stores_net_revenue_last_30_days(conn),
            "mom_revenue_change_by_category": sql_mom_revenue_change_by_category(conn),
            "return_rate_by_store": sql_return_rate_by_store(conn),
            "avg_transaction_value_by_region": sql_avg_transaction_value_by_region(conn),
            "top_10_customers_by_lifetime_spend": sql_top10_customers_by_lifetime_spend(conn),
        }


def main():
    """Run SQL analytics and write analytics.json."""
    results = run_sql_analytics()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, default=str)

    print(f"Analytics written to {OUTPUT_PATH}")
    for key, value in results.items():
        print(f"  {key}: {len(value)} rows")


if __name__ == "__main__":
    main()
