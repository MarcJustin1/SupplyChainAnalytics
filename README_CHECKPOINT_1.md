# Checkpoint 1: ETL foundation

**Recorded:** October 16, 2026. This is a historical record of the initial Python/Jupyter environment, cleaning validation, and PostgreSQL staging-to-analytics design. Modeling, forecasting, and review scenarios were added after this checkpoint and are described in the current README.

At this checkpoint, file preparation and offline cleaning verification were complete. Authenticated staging/analytics loads and live SQL reconciliation were pending. The record distinguishes implementation evidence from database execution evidence.

## Architecture and design decisions

The original DataCo CSV remains the reconciliation reference. Notebook 01 normalizes column names and preserves values as text in `staging.dataco_raw`. Notebook 02 validates and transforms staging data in Python, then loads typed `analytics.order_items_clean`. Notebook 03 reads analytics for aggregate exploration.

The source layer supports reprocessing when rules change. Analytics provides explicit types and an item primary key. Local CSV consumers restore identifier, date, numeric, and Boolean types explicitly because CSV carries no schema.

Reusable code lives in `src/postgres_import.py`, `src/clean_data.py`, and `src/etl_database.py`. The notebooks connect these functions to the analysis narrative. `src/build_cleaning_notebook.py` validates the maintained cleaning notebook without regenerating it.

## Cleaning rationale

Column names use snake_case. Surrounding whitespace is removed and empty text becomes missing. Explicit numeric/date parsing treats malformed values as failures. Identifiers and postal codes remain text. Required keys are nonmissing and item keys are unique.

All rows remain, including negative profits and canceled/suspected-fraud orders. Quality flags record conflicting keys, quantities, shipping days, discount ranges, sales reconciliation, late-label agreement, and within-order consistency. These checks separate structural failures from discrepancies requiring business interpretation.

Customer emails, passwords, names, street addresses, customer postal codes, and precise coordinates are excluded. Product description is excluded when entirely empty. Customer IDs and broad geography remain, so analytics is not anonymous and raw staging retains sensitive source fields.

## Recorded validation

| Check | Result at the checkpoint |
|---|---|
| Source shape | 180,519 rows and 53 columns |
| Cleaned shape | 180,519 rows and 46 columns |
| Distinct orders | 65,752 |
| Unique order-item IDs | 180,519 |
| Rows retained with flags | 4,423 |
| Cleaning comparison | Byte-for-byte agreement with the established export for the same source |
| Notebook structure/code | Three active notebook schemas and Python cell syntax validated |
| PostgreSQL types | Offline compilation of text keys, timestamps, integers, and Booleans |
| Local endpoint | PostgreSQL responded at localhost:5432 and required authentication |
| Authenticated loads | Pending at this checkpoint |

The 4,423 flagged rows reflected disagreement between the source late label and shipping-day comparison. Cancellation semantics were an interpretation issue rather than a basis for deletion.

## Loading and provenance

Imports run inside transactions and refuse existing tables. Analytics loading adds an item primary key and order/date indexes, then reconciles row counts, distinct orders, gross sales, and discounted sales before commit. Chunked insertion remains part of the same transaction.

CSV manifests fingerprint original bytes. Staging manifests fingerprint a deterministic CSV representation, read in item-key order. These hashes describe different representations. CSV issue reports contain original line positions; staging reports identify order/item keys without inventing source line numbers.

| Artifact | Evidence |
|---|---|
| `schema.csv` | Cleaned column types and missing counts |
| `quality_summary.csv` | Flagged-row count per check |
| `quality_issues.csv` | Affected items/orders and issue labels |
| `manifest.json` | Source representation, shape, exclusions, totals, and checks |
| `postgres_analytics_verification.csv` | Reconciliation after a successful analytics load |

A record can trigger several flags, so summed check counts can exceed distinct flagged rows. Existing artifacts have their own provenance; their presence alone does not establish a fresh load.

## Interpretation and remaining scope

One row represents an order item. Delivery rates use validated order-level records. January 2018 is the final observed month, not a complete reporting year. Shipping timestamps do not establish customer receipt time. Currency, profit aggregation grain, and cancellation treatment remained unresolved.

At this stage, controlled refresh/version history, dedicated loading/reporting accounts, downstream models, and the Power BI report remained outside the completed scope. Current documentation records later additions without changing this checkpoint's historical validation boundary.
