# Sampling source tables for column statistics

**Date:** 2026-11-14

**Sources:**

- ibis-framework 12.0.0 (`Table.sample`), google-cloud-bigquery 3.40.1, DuckDB through ibis.
- BigQuery: `kaggle_retail.fact_sales_normalized` (1,000,000 rows, 79 MB), `dim_stores` (500
  rows), `dim_products` (210 rows), and `bigquery-public-data.samples.natality` (137,826,763 rows,
  23.6 GB). Queries run with the query cache off; bytes read from the job statistics.
- DuckDB: generated tables of 1,000,000, 50,000, and 500 rows, three draws per fraction.

**Used by:** [Plan 43](../../plans/43-agent-improvements.md).

Unmarked claims were executed as described.

---

## 1. Requirement

Column statistics on a source table never read the whole table: they run on a sample that starts
at fraction 0.001 and grows tenfold until it holds at least 10,000 rows (the user's rule).
Compute results and the stats tools stay exact (fraction 1.0).

## 2. `Table.sample` compiles to `TABLESAMPLE`

`Table.sample(fraction, /, *, method="row" | "block", seed=None)` compiles to:

| Dialect | `method="block"` | `method="row"` |
|---|---|---|
| BigQuery | `TABLESAMPLE system (n PERCENT)` | `WHERE RAND() <= f` (reads the whole table) |
| DuckDB | `TABLESAMPLE system (n PERCENT)` | `TABLESAMPLE bernoulli (n PERCENT)` |
| Postgres | `TABLESAMPLE system (n)` | `TABLESAMPLE bernoulli (n)` |

Compiled with `ibis.to_sql` for all three; executed on BigQuery and DuckDB only. Postgres
execution: **[verify]** (no instance available).

Block sampling is the method that reduces what BigQuery reads.

## 3. BigQuery

`SELECT COUNT(*), COUNT(col)` over a block sample:

| Table | Fraction | Rows sampled | Bytes processed | Bytes billed |
|---|---|---|---|---|
| fact_sales_normalized (1M) | 0.001, 0.01, 0.1, 1.0 | 1,000,000 each | 8,000,000 | 10,485,760 (the 10 MB minimum) |
| dim_stores (500) | 0.001 … 1.0 | 500 each | 5,500 | 10,485,760 |
| natality (137.8M) | 0.001 | 997,931 | 7,977,801 | 10,485,760 |
| natality (137.8M) | 0.01 | 998,842 | 7,977,801 | 10,485,760 |
| natality (137.8M) | 0.1 | 12,982,515 | 103,711,415 | 103,809,024 |

- A block sample returns at least one storage block. A table that fits one block (here up to
  79 MB, 1M rows) comes back whole at any fraction.
- On a large table, bytes billed scale with the sample: 8 MB at 0.001 instead of ~1.1 GB for the
  full column (the dry run estimated the same bytes as the run).
- Starting at 0.001, the 10,000-row rule stops at the first attempt on `fact_sales_normalized` and
  `natality`. A table under 10,000 rows (the DIM tables) escalates to 1.0: four queries, each
  billed the 10 MB minimum.
- `SELECT * … LIMIT 20` on `fact_sales_normalized` billed 79,691,776 bytes, the whole table:
  `LIMIT` does not reduce what BigQuery reads. `sample_rows` uses `LIMIT`.
- Rows in one block are stored together, so a block sample is clustered by load order rather
  than spread uniformly. **[verify]** how this skews values on tables loaded in time order.

## 4. DuckDB

`COUNT(*)` over a block sample, three draws:

| Rows | 0.001 | 0.01 | 0.1 | 1.0 |
|---|---|---|---|---|
| 1,000,000 | 0, 2,048, 2,048 | 24,576, 12,288, 18,432 | 100,352, 121,408, 90,112 | 1,000,000 |
| 50,000 | 0, 0, 0 | 0, 0, 0 | 4,096, 2,048, 2,048 | 50,000 |
| 500 | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 | 500 |

DuckDB samples whole vectors of 2,048 rows, so small fractions of small tables often return no
rows. The tenfold escalation reaches 1.0 for tables under ~100,000 rows and stops at 0.01 for the
1M-row table.

## 5. What a sample can and cannot show

- Value lists and counts: the most frequent values of a column appear in any sample of 10,000
  rows; rare values may not.
- Nulls: the sampled null rate estimates the table's.
- Keys: a sample can show duplicate values in a key column, but cannot prove a key is unique.
- Bounds: the min and max of a sample understate the table's range. `date_range` reads one column
  of the whole table (8 MB for `sales_date` on the fact table) and stays exact.

## Update — 2026-11-15

The helper uses only the Ibis API (`Table.sample(f, method="block")`) and counts the rows each
attempt returns, so it needs no dialect-specific code. Tests run it on DuckDB, and a Postgres
run is not needed. §2's table stays as the reason for `method="block"`: through the same call,
`method="row"` reads the whole table on BigQuery.

## Update — 2026-11-16: row counts

Measured through the Ibis API, `table.count()` → `SELECT COUNT(*) FROM t`:

| Backend | Table | Unfiltered `count()` | Filtered count (`WHERE col IS NOT NULL`) |
|---|---|---|---|
| BigQuery | fact_sales_normalized (1M) | 0 bytes processed, 0 billed | 8 MB processed, 10 MB billed |
| BigQuery | dim_stores (500) | 0 bytes, 0 billed | 10 MB billed |
| BigQuery | natality (137.8M) | 0 bytes, 0 billed | 1.10 GB billed |
| DuckDB | 50M generated rows | 1.5 ms warm (`avg` of one column: 7.8 ms) | — |

- Only an unfiltered count is free on BigQuery. Any `WHERE` clause reads the filtered column.
- **One-shot fraction on DuckDB.** With `f = 10,000 / N`, a block sample often returns fewer
  than 10,000 rows. Over 10 draws per table, the number of draws that came back short was:

  | Rows | Fraction | Draws below 10,000 rows | Range returned |
  |---|---|---|---|
  | 50M | 0.0002 | 7 | 4,096–16,384 |
  | 1M | 0.01 | 5 | 4,096–28,672 |
  | 50k | 0.2 | 3 | 6,144–16,384 |
  | 15k | 0.667 | 2 | 8,192–15,000 |

- Postgres `COUNT(*)` reads the table (MVCC keeps no exact row count; `pg_class.reltuples` is
  an estimate). **[verify]** Not run.

## Update — 2026-11-16: fraction with a 3× margin

DuckDB block samples at `f = min(1, 3 × 10,000 / N)`, 50 draws per table:

| Rows | Fraction | Draws below 10,000 rows | Range returned |
|---|---|---|---|
| 50M | 0.0006 | 0 | 12,288–47,104 |
| 1M | 0.03 | 0 | 10,240–53,248 |
| 100k | 0.3 | 1 | 7,840–45,056 |
| 50k | 0.6 | 0 | 13,136–40,960 |
| 31k | 0.968 | 0 | 24,856–31,000 |

1 short draw in 250.
