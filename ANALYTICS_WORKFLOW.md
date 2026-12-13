# Analytics methodology and output contracts

The project separates item-level commercial analysis from order-level delivery analysis. PostgreSQL preserves raw text in `staging.dataco_raw` and typed, validated records in `analytics.order_items_clean`. Local exports retain explicit source labels rather than substituting silently for database inputs.

## Analytical stages

| Notebook | Input | Result |
|---|---|---|
| 01 PostgreSQL import | Original CSV | Raw staging and count reconciliation |
| 02 data cleaning | PostgreSQL staging | Clean item table, quality flags, schema, and provenance |
| 03 data understanding | PostgreSQL analytics | Completeness, coverage, monthly orders, market sales, delivery counts |
| 04 predictive modeling | PostgreSQL analytics | Order-risk model, evaluation, and test predictions |
| 05 monthly forecasting | PostgreSQL analytics | Rolling comparison, holdout evaluation, three-month projection |
| 06 prescriptive scenarios | Selected classifier run | Daily review-policy comparison and capacity sensitivity |

Notebook 03 implements descriptive summaries. Geographic and shipping-mode comparisons identify associations; causal explanations are not established. Model fitting is separate in notebook 04. Notebook 06 consumes its historical predictions rather than monthly forecast totals.

## Order construction and eligibility

`prepare_orders` validates required fields, unique nonmissing item keys, binary late labels, and consistency of attributes across items. A single grouped representation supports conflict checks, order attributes, basket size, category count, quantities, and gross sales. Native sums retain missing totals with `min_count=1`. Dominant category follows quantity, with alphabetical labels breaking ties.

Canceled and suspected-fraud orders are excluded using historical statuses. The population audit records all orders, individual exclusions, their union, and eligible orders. No blanket exclusion follows from `has_quality_issue`. Retrospective eligibility limits applicability to all orders available at placement.

The feature allowlist includes shipping mode, scheduled days, destination market/region/country, customer segment, basket features, and order calendar fields. Actual shipping days, shipping timestamps, delivery/order status, realized profit, quality flags, IDs, and full-period customer aggregates are excluded. Order-time availability of retained features remains a business assumption.

## Classifier evaluation

Unique calendar dates define approximately 70% training, 15% validation, and 15% test periods. The 14 days before validation/test remain embargoed. Observed shipping lag is audited against this gap as a proxy for label maturity. Orders are aggregated before splitting. Returning customers can cross periods while customer IDs remain outside the model.

Training-only pipelines learn median imputation, scaling, and categorical encoding. Candidates are a prevalence baseline, logistic regression, and a constrained random forest. Validation average precision selects the model, with lower Brier score breaking ties. Validation F1 selects the threshold over a fixed 0.10-0.90 grid. The baseline can win. The selected training-only model stays frozen for the test.

Candidate validation probabilities are cached. Average precision, ROC-AUC, and Brier score remain constant across the threshold grid; only threshold-dependent metrics are recalculated.

| Evidence | Interpretation |
|---|---|
| Average precision and ROC-AUC | Ranking performance against the prevalence baseline |
| Precision, recall, F1 | Classification at the selected threshold |
| Brier score and reliability bins | Probability error and observed agreement |
| Confusion matrix | Correct/incorrect decision counts |
| Mode/region metrics | Subgroup performance; groups below 100 orders are flagged |
| Validation permutation importance | Ranking-score change after feature shuffling |

Permutation importance uses a seeded validation sample without altering the tested model. Correlated features can share importance. Display bins are Low <=33%, Medium >33% to 66%, and High >66%, separate from the classification threshold. Probability calibration and future temporal stability remain unproven.

## Classifier artifacts

Each run creates `outputs/predictive/<run_id>/` without overwriting an existing run.

| Artifact | Content |
|---|---|
| `population_audit.csv`, `split_summary.csv` | Inclusion counts, time boundaries, class rates, and embargo counts |
| `validation_metrics.csv`, `validation_thresholds.csv` | Candidate and threshold comparison |
| `test_metrics.csv`, `confusion_matrix.csv` | Frozen model and baseline evaluation |
| `historical_test_predictions.csv` | One held-out eligible order per row, labels, probability, band, cutoff, source, and version |
| `risk_group_summary.csv` | Counts, mean probabilities, observed rates, and decisions by display band |
| `calibration.csv`, `group_metrics.csv` | Reliability and subgroup diagnostics |
| `validation_permutation_importance.csv` | Explanatory feature importance |
| `late_delivery_model.joblib`, `model_manifest.json` | Fitted pipeline and provenance |

The fingerprint covers eligible order features/labels rather than every source column. Streaming UTF-8 CSV hashing retains the existing representation. Joblib bundles are executable serialization requiring trusted artifacts and compatible packages.

Optional publication is disabled by default. Notebook 04 transactionally creates `ml.delivery_test_predictions`, `ml.delivery_model_metrics`, and `ml.delivery_population_audit`, checking existing targets and row counts. This is an initial handoff rather than an incremental registry.

## Capacity-constrained review

Notebook 06 pins a classifier run and compares risk ranking with arrival order on the same test orders. Both policies share daily capacity and deterministic order-ID tie-breaking. Each policy is sorted once, followed by grouped daily selection; daily population totals are reused.

Review precision is the observed late fraction among reviewed orders. Late capture is reviewed late orders divided by all late orders. Sensitivity covers 5, 10, 20, and 100 reviews/day. Capacity above available volume makes the policies equivalent.

The full day's queue is assumed available before allocation. This is retrospective batch prioritization. Real-time decisions, review costs, staffing, and intervention effects require additional evidence. Associated order value does not measure recoverable revenue.

## Reporting and evidence boundaries

Order-grain predictions remain separate from item facts to avoid multiplied counts. Missing test predictions identify orders outside the held-out population rather than zero risk. Model version, population, historical period, and forecast readiness accompany report results.

Historical manifests identify their sources. `outputs/model_validation/` and `outputs/forecast_validation/` hold separately labeled offline evidence. Optimization checks compare implementations against local data and preserved source versions. Current database contents and Power BI rendering remain separate verification boundaries.

Monthly target definitions, rolling evaluation, empirical uncertainty, and underperformance are documented in [FORECASTING_GUIDE.md](FORECASTING_GUIDE.md).
