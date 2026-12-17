# Observations & Cleaning Rationale

This document captures the data-quality observations made during profiling and the deliberate decisions implemented in `src/cleaner.py`.  
All counts and examples come directly from the raw files in `data/raw/`.

## Transactions (`transactions.csv`)

- **505 rows**, 8 columns.
- **15 duplicate `transaction_id`s** (30 rows involved).  
  Every duplicated ID is an *exact* duplicate — date, store, product, customer, quantity, unit price, and total amount are identical.  
  **Decision:** Drop the duplicates, keep the first occurrence.  
  **Rationale:** A sales fact table should have one row per transaction. Keeping both would double-count revenue, transaction volume, and return rates with no additional information.

- **~30 rows with negative quantity and/or total_amount** (returns).  
  **Decision:** Keep them and add an explicit `is_return` flag.  
  **Rationale:** Returns are real business events. The analytics requirements ask for net revenue (returns reduce revenue) and return-rate calculations. Excluding them would understate activity and distort those metrics.

- **40 rows with missing `customer_id`**.  
  **Decision:** Keep them and fill the null with the sentinel value `"GUEST"`.  
  **Rationale:** The challenge itself (Part 4, question 5) explicitly refers to “guest/anonymous transactions” that must be excluded from customer-level spend rankings. The only column that can express anonymity is `customer_id`. The rest of each row is complete and valid, so these are treated as legitimate guest checkouts rather than data errors.

- **Mixed date formats** in `transaction_date`  
  The column contains a mix of `YYYY-MM-DD`, `MM/DD/YYYY`, and `DD-MM-YYYY` strings.  
  **Decision:** Normalize all of them in the cleaner with an explicit multi-format parser (`_parse_mixed_dates`).  
  **Rationale:** Date standardization is a cleaning responsibility. After this step the column is a true datetime with zero nulls, so the loader never has to drop rows for format reasons.

## Stores (`stores.csv`)

- **16 rows**, 15 unique `store_id`s.
- **One duplicate key: `S007`**.  
  The two rows differ *only* in `store_name` (“Downtown Rochester” vs “Rochester Downtown”).  
  City, state, zip, region, and opened_date are identical.  
  **Decision:** Deduplicate on `store_id`, keep the first occurrence.  
  **Rationale:** A store dimension must contain exactly one row per store. The name difference is cosmetic; both rows represent the same physical location. Keeping both would break the star-schema grain and cause double-counting on every join to the fact table.

- **Two stores missing `region`** (S013 and S014, both in Portland, OR).  
  **Decision:** Fill with `"Unknown"`.  
  **Rationale:** Preserve the stores so their sales are not lost. Downstream analytics can treat “Unknown” as its own group or filter it as needed.

## Products (`products.csv`)

- **32 rows**, 30 unique `product_id`s.
- **Two duplicate keys:**
  - **P012** — exact duplicate (every column identical).  
    **Decision:** Drop the duplicate.
  - **P005** — same product name, category, and supplier, but two different `unit_price` values (150.11 and 141.61).  
    **Decision:** Keep the row with the higher price.  
    **Rationale:** A product dimension requires one row per `product_id`. No effective date, price type, or “current price” indicator exists, so either price is equally arbitrary. The higher price was chosen only because it is deterministic (sort descending). This is explicitly noted as a temporary modeling choice that can be revisited (average, flag the conflict, effective-dated price history, etc.).

- **5 products missing `category`**.  
  **Decision:** Fill with `"Unknown"`.  
  **Rationale:** Preserve the products. Category-level analytics will surface the Unknown bucket rather than silently dropping sales.

## Referential Integrity (Orphan Keys)

After cleaning, 8 transaction rows reference keys that do not exist in the dimension files:

- **5 rows** reference store IDs not present in `stores.csv`: S016, S017, S018, S019
- **3 rows** reference product IDs not present in `products.csv`: P031, P032

**Decision:** These rows are dropped during the load (they fail the join to `dim_store` or `dim_product` and are removed by the `dropna` on the foreign keys).  
**Rationale:** A star schema requires every fact row to have valid dimension keys. Retaining them would violate referential integrity. The counts are small and there is no additional information in the source files that would let us reconstruct the missing stores or products. This exclusion is intentional and documented rather than silent.

Resulting fact table grain: 490 cleaned transactions − 8 orphans = **482 rows** in `fact_sales`.
