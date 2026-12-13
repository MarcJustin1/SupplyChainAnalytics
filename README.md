# Supply Chain Analytics

This project examines commercial performance and delivery risk in the DataCo supply chain dataset. Python handles validation, order-level modeling, and monthly forecasting; PostgreSQL separates preserved source values from typed analytics data. Power BI specifications and a static web dashboard present the descriptive, diagnostic, predictive, and review-planning results.

The analytical design follows the data grain. The source contains **180,519 order items across 65,752 orders**, covering January 2015 through January 2018. Sales summaries use item measures, while delivery outcomes and model predictions use one record per order.

## Pipeline architecture

| Stage | Notebook | Responsibility |
|---|---|---|
| Raw ingestion | `01_postgresql_import.ipynb` | CSV import into `staging.dataco_raw`, preserving all 53 source columns as text |
| Cleaning | `02_data_cleaning.ipynb` | Parsing, key checks, diagnostic flags, and typed analytics loading |
| Understanding | `03_data_understanding.ipynb` | Completeness, coverage, monthly orders, market sales, and delivery summaries |
| Order risk | `04_predictive_modeling.ipynb` | Chronological classifier comparison and historical test predictions |
| Monthly forecasting | `05_monthly_late_delivery_forecasting.ipynb` | Three-month eligible-volume, late-count, and late-rate projections |
| Review scenarios | `06_prescriptive_scenarios.ipynb` | Equal-capacity comparison of risk ranking and arrival order |

Reusable transformations and estimators live in `src/`; notebooks connect inputs, methods, and results. Database notebooks use PostgreSQL explicitly. Standalone CSV cleaning and offline validation remain separately identified source paths.

## Data preparation

Cleaning retains every item row, including canceled orders and negative profits. Identifiers and postal codes remain text. Malformed numeric/date values and ambiguous keys stop processing; business-semantic discrepancies become diagnostic flags. The inspected snapshot retains **4,423 flagged rows** rather than treating every flag as a deletion rule.

The analytics layer excludes customer credentials, names, street addresses, customer postal codes, and precise coordinates. Customer IDs and broad geography remain, so this layer is not anonymous. Quality summaries, issue records, schema metadata, and source fingerprints provide an audit trail under `outputs/cleaning/`.

Staging and analytics loads use transactions and refuse existing destination tables. Analytics reconciliation covers rows, distinct orders, gross sales, and discounted sales before commit. The current loaders implement guarded initial loads; incremental refresh is outside their scope.

## Modeling and interpretation

The classifier compares a prevalence baseline, logistic regression, and a constrained random forest. Order aggregation precedes chronological splitting. Fourteen-day maturity gaps separate training, validation, and test periods. Preprocessing is learned on training data; model and threshold selection use validation data; the final model stays frozen during test evaluation.

Monthly forecasting compares four predefined methods using rolling origins and a final three-month holdout. The selected historical run projects February-April 2018. Its final holdout late-count MAE was **214.98 orders**, versus **19.38** for the last-month baseline, so its artifacts identify the projections as demonstration-only.

Review scenarios measure how many historically late orders fall within a fixed review capacity. Captured late orders describe prioritization performance; intervention effects and savings are unobserved. Retrospective cancellation/fraud exclusions, source-label semantics, feature availability, currency, and profit grain remain explicit interpretation limits.

## Project layout and environment

| Location | Contents |
|---|---|
| `src/` | Cleaning, database access, modeling, forecasting, and provenance helpers |
| `notebooks/` | Six analytical stages with explanatory notes |
| `data/raw/` and `data/processed/` | Preserved source and local cleaned export |
| `outputs/` | Audit reports, timestamped runs, and validation evidence |
| `interface/supply-chain-dashboard/` | Static dashboard and snapshot preparation |
| `tests/` | Analytics regression checks |

The local interpreter is `.venv/Scripts/python.exe`. `requirements.txt` defines dependency ranges and `requirements-lock.txt` records the pinned environment. `start_jupyter.bat` opens the notebooks with the **Supply Chain Analytics** kernel. PostgreSQL defaults are `localhost:5432`, database `SupplyChainAnalyticsDataCo`, user `postgres`; connection helpers collect passwords through hidden prompts.

Data, output artifacts, credentials, local environments, and `.project-backups/` are excluded by `.gitignore`. Notebook outputs can contain historical results independently of the current source files.

## Supporting documentation

- [Analytics methods and output contracts](ANALYTICS_WORKFLOW.md)
- [Monthly forecasting methodology](FORECASTING_GUIDE.md)
- [Power BI report specification](POWER_BI_REPORT_IMPLEMENTATION.md)
- [Historical ETL checkpoint](README_CHECKPOINT_1.md)
- [Optimization and verification record](OPTIMIZATION_NOTES.md)
- [Web dashboard implementation](interface/supply-chain-dashboard/README.md)

Existing manifests identify the sources of historical runs. Offline regression checks establish behavior against local files; they do not verify current live PostgreSQL contents or the rendered state of a Power BI report.
