# Mindex Data Engineer Code Challenge

A small, production-minded pipeline that profiles, cleans, models, and analyzes retail transaction data from three legacy CSV exports.

## Setup (Windows 11)

**Important:** On some Windows systems an Application Control policy blocks `pip.exe` directly.  
Always use the module form:

```powershell
# From the project root (the folder that contains src/ and requirements.txt)

# Optional but recommended: create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
python -m pip install -r requirements.txt
```
## Notes

- `__pycache__/` folders (and `.pyc` files) are created automatically by Python when scripts are run. They are harmless and standard. A `.gitignore` is included so they are excluded if you zip or version-control the project.
- `.pytest_cache/` is suppressed by default via `pytest.ini` (`-p no:cacheprovider`).

## Project Structure

```
├── README.md
├── Observations.md
├── requirements.txt
├── pytest.ini               # disables .pytest_cache creation
├── data/
│   └── raw/                 # original source CSVs (copied for local runs)
├── output/                  # generated artifacts
└── src/
    ├── pipeline.py          # profiling entry point
    ├── cleaner.py           # cleaning transformations
    ├── loader.py            # star-schema build
    ├── analytics.py         # official SQL analytics
    ├── analytics_verify.py  # pandas cross-checks
└── tests/
	└── test_pipeline.py     # pytest coverage
```

### How to run

From the project root:

```powershell
# 1. Install dependencies (use python -m pip to avoid Windows Application Control blocks)
python -m pip install -r requirements.txt

# 2. Profile the raw data (writes output/profiling_report.json)
python src/pipeline.py

# 3. Smoke-test the cleaning functions (prints row counts and sample rows)
python src/cleaner.py

# 4. Build the star-schema warehouse (writes output/warehouse.db)
python src/loader.py

# 5. Run the official analytics (writes output/analytics.json)
python src/analytics.py

# 6. Optional: pandas cross-check of the same five questions (prints results)
python src/analytics_verify.py

# 7. Run the test suite (pytest.ini disables .pytest_cache creation)
python -m pytest src/test_pipeline.py -v
```

Typical end-to-end sequence for a reviewer:
```powershell
python -m pip install -r requirements.txt
python src/pipeline.py
python src/loader.py
python src/analytics.py
python -m pytest src/test_pipeline.py -v
```

## Data Quality Findings

Issue:     Mixed date formats (YYYY-MM-DD, MM/DD/YYYY, DD-MM-YYYY)
File:      transactions
Count:     ~20+
Decision:  Normalize in cleaner with explicit multi-format parser
Rationale: Date standardization belongs in cleaning; produces a true datetime column with zero nulls

Issue:     Negative quantity / total_amount (returns)
File:      transactions
Count:     30
Decision:  Keep and add is_return flag
Rationale: Returns are real business events; excluding them would understate activity and distort net revenue

Issue:     Missing customer_id
File:      transactions
Count:     40
Decision:  Keep, fill with "GUEST"
Rationale: Guest checkouts are valid; analytics later exclude them where required

Issue:     Duplicate transaction_id
File:      transactions
Count:     15
Decision:  Drop duplicates, keep first
Rationale: Exact duplicates add no information; first occurrence is sufficient

Issue:     Duplicate store_id (S007)
File:      stores
Count:     1
Decision:  Deduplicate, keep first
Rationale: Same location with two slightly different names; one row per store_id is required for the dimension

Issue:     Missing region
File:      stores
Count:     2
Decision:  Fill with "Unknown"
Rationale: Preserve the stores; downstream analytics can treat Unknown as its own group

Issue:     Duplicate product_id with conflicting price (P005)
File:      products
Count:     1
Decision:  Keep row with higher unit_price
Rationale: Temporary resolution so the dimension has one row per product; final price strategy documented in modeling section

Issue:     Missing category
File:      products
Count:     5
Decision:  Fill with "Unknown"
Rationale: Preserve products; category-level analytics will surface the Unknown bucket

Issue:     Orphan keys (transactions referencing missing stores or products)
File:      transactions
Count:     8 (5 missing stores: S016–S019; 3 missing products: P031, P032)
Decision:  Drop during load (failed dimension joins)
Rationale: Star schema requires valid foreign keys. Source dimension files do not contain these IDs, so the rows are excluded to preserve referential integrity. Documented rather than silent.

## Schema Design

The warehouse is a classic star schema stored in `output/warehouse.db`.

Table:       dim_date
Grain:       one row per calendar day in the transaction window
Key columns: date_key (YYYYMMDD integer)
Notes:       Calendar attributes (year, month, month_name, quarter, day_of_week, is_weekend, etc.)

Table:       dim_store
Grain:       one row per store
Key columns: store_key (surrogate), store_id (natural)
Notes:       

Table:       dim_product
Grain:       one row per product
Key columns: product_key (surrogate), product_id (natural)
Notes:       Price conflict for P005 resolved in cleaning (higher price kept)

Table:       fact_sales
Grain:       one row per cleaned transaction that has valid dimension keys
Key columns: sales_key (surrogate), transaction_id (natural)
Notes:       Foreign keys: date_key, store_key, product_key. Returns kept via signed total_amount + is_return flag. Guests kept as customer_id = 'GUEST'. 8 orphan-key rows excluded (see Data Quality Findings). Final row count: 482.

### Design decisions and rationale

**Surrogate keys (store_key, product_key, date_key, sales_key)**  
These are artificial integer keys not present in the source data. They were added for the following reasons:

- They give every table a simple, single-column primary key.
- They follow the conventional star-schema pattern taught in dimensional modeling.
- They would insulate the warehouse if source system keys ever changed (not a concern with this static extract).

**Trade-off acknowledged:** At this data volume (~500 transactions) the surrogates provide little practical benefit. Using the natural keys (store_id, product_id, transaction_id, and the date itself) would have been simpler and equally correct. The surrogates were retained mainly for pedagogical clarity and to match common warehouse conventions.

**Separate dim_date table**  
The challenge README explicitly requires a dim_date dimension “with calendar attributes for every date in the transaction window.” That is the primary reason it exists.  

Secondary benefits:
- Pre-computed calendar attributes avoid repeating date logic in every analytics query.
- Consistent dimensional pattern with the other tables.

**Trade-off acknowledged:** In a system of this size it would often be simpler to keep transaction_date directly on fact_sales and derive calendar attributes in SQL or pandas. The separate date dimension was included because the requirements asked for it, not because it was the only viable design.

**Returns**  
Negative-quantity / negative-amount rows are retained. Net-revenue calculations use the signed total_amount. An is_return flag makes filtering explicit.

**Guest / anonymous transactions**  
Rows with a missing customer_id are kept and labeled 'GUEST'. Customer-level analytics (e.g., top customers by spend) exclude them; all other metrics include them.

**Multi-price product (P005)**  
Resolved in cleaning by keeping the higher unit price so the product dimension has exactly one row per product_id. This is a temporary, deterministic choice; a production system would likely use effective-dated pricing or a separate price history table.

## Analytics 

The five business questions are answered with SQL (official path).  
Pandas cross-checks live in a separate script for verification (analytics_verify.py).

Implementation: SQL (via sqlite3)
Role:          Official — writes output/analytics.json
Location:      src/analytics.py

Implementation: pandas
Role:          Cross-check / alternative
Location:      src/analytics_verify.py

**Why SQL is the primary path**  
The modeled data lives in the SQLite warehouse. Expressing the questions in SQL keeps the logic next to the data, makes the grain and joins explicit, and matches how a reviewer would typically query a star schema. The pandas versions exist so the same results can be verified independently.

### 1. Top 5 stores by net revenue (most recent 30-day window)
- Returns reduce revenue (signed total_amount is used).
- The 30-day window is calculated from the **maximum date present in the data**, not the system clock.  
  The extract ends in June 2026; using DATE('now') would produce an empty result because today is December 2026.  
  The CTE makes the “most recent 30 days *of data*” interpretation explicit.

### 2. Month-over-month revenue change (%) by product category
- Uses LAG() partitioned by category and ordered by year/month to obtain the prior month’s revenue.
- Percentage change is (current - previous) / previous. First month of each category is NULL.

### 3. Return rate by store
- Return rate = return transactions ÷ total transactions.
- Stores with a rate > 10% are flagged (flag_high_return_rate = 1).

### 4. Average transaction value by region
- Return transactions are excluded.
- Grouped by the store’s region (including the “Unknown” region created during cleaning).

### 5. Top 10 customers by lifetime spend
- Guest/anonymous transactions (customer_id = 'GUEST') are excluded, per the requirements.
- Includes transaction count and average order value.

**Observation worth noting in an interview:**  
The combined spend of all guest transactions (~$12,164 across 40 rows) is higher than the top individual customer (~$3,078).  
We still excluded guests from the ranking because the requirements explicitly asked for it, but the magnitude of anonymous spend is a useful business signal (high walk-up volume, possible loyalty opportunity, etc.) and is worth mentioning even though it was not requested.

## Tests

Tests live in `src/test_pipeline.py` and cover:

- Profiling function (normal case + two edge cases: empty DataFrame, all-null column)
- Cleaning transformations (currency stripping + return flagging, duplicate transaction_id removal, store deduplication, product price-conflict resolution)
- Analytics (loads a tiny controlled SQLite fixture and asserts the top-stores query returns the expected ranking and amounts)

Run with:
```powershell
python -m pytest src/test_pipeline.py -v
```

## Architecture Overview

```
data/raw/*.csv
       │
       ▼
┌─────────────┐
│  profiler   │  → output/profiling_report.json
└─────────────┘
       │
       ▼
┌─────────────┐
│   cleaner   │  (mixed dates, currency, dups, guests, returns…)
└─────────────┘
       │
       ▼
┌─────────────┐
│   loader    │  → output/warehouse.db
│             │     dim_date, dim_store, dim_product, fact_sales
└─────────────┘
       │
       ▼
┌─────────────┐
│  analytics  │  → output/analytics.json
└─────────────┘
       │
       ▼
┌──────────────────┐
│ analytics_verify │  (optional pandas cross-check)
└──────────────────┘
```

Entry points:
- `python src/pipeline.py` — profiling only
- `python src/loader.py` — clean + load warehouse
- `python src/analytics.py` — run the five SQL questions
- `python -m pytest src/test_pipeline.py` — test suite

## Productionization Notes

If this pipeline moved beyond a one-off challenge, the main changes would be:

**Orchestration**  
Schedule the full run (profile → clean → load → analytics) with a lightweight orchestrator (Prefect, Dagster, or even a simple cron + structured logging). Each step would be a discrete task with clear success/failure signals.

**Incremental loads**  
Replace the current full-reload pattern with a watermark on `transaction_date` (or `transaction_id`). Only new or changed rows would be processed and merged into the warehouse. Dimensions would be upserted rather than replaced.

**Observability**  
- Log row counts in/out of each stage and alert on unexpected drops.
- Persist rejected or quarantined rows (e.g., still-unparseable dates, orphan keys) to a side table for review.
- Emit simple metrics (records processed, return rate, load duration) to a monitoring system.
- Add data-quality checks (e.g., Great Expectations or custom assertions) that fail the pipeline if thresholds are breached.

**Other production concerns**  
- Externalize configuration (paths, thresholds, sentinel values) instead of hard-coding.
- Make the pipeline idempotent and safe to re-run.
- Add retries and alerting on failure.
- Store the warehouse in a proper database (Postgres, BigQuery, etc.) rather than a local SQLite file.

## What I’d Do Differently With More Time

- Treat the multi-price product (P005) with an effective-dated price history or a separate price table instead of arbitrarily keeping the higher price.
- Add stronger referential-integrity validation before the load (and quarantine orphans instead of silently dropping them).
- Expand the test suite to cover the other four analytics questions with fixtures.
- Introduce a proper package layout, type hints throughout, and a CI workflow that runs the tests and the end-to-end pipeline on every change.
- Parameterize the 30-day window and other magic values so they can be overridden without code changes.