# Monthly late-delivery forecasting methodology

Notebook 05 models monthly eligible volume, source-labeled late-order volume, and late rate. Notebook 04 answers the separate question of individual order probability. Both use `prepare_orders` for population consistency; monthly forecasting does not require classifier training.

## Target and coverage

Monthly observations count distinct orders by placement month after retrospective cancellation/fraud exclusions. Late orders have `late_delivery_risk = 1`; late rate is late orders divided by eligible orders. The target describes orders placed in a month that eventually receive the label, rather than packages physically arriving late during that month.

The source reaches January 31, 2018, so the selected run projects **February-April 2018**. These dates follow the historical cutoff rather than the current calendar.

Edge months are excluded when observations do not reach the first/last calendar day. Missing interior months stop processing rather than becoming zero-volume months. Remaining months are assumed complete; calendar boundaries do not verify full extraction or mature labels at each historical origin. At least 33 included months support evaluation; the selected run contains 37.

## Transformations and methods

Eligible volume is modeled in log space. Late rate uses a half-count-smoothed logit to avoid infinite values at zero/one. Inverse transformation keeps volume positive and rates bounded; late count derives from the same volume/rate pair.

| Candidate | Projection in transformed space |
|---|---|
| Last month | Repeats the most recent volume and rate |
| Trailing three months | Repeats the mean of the latest three log volumes and logit rates |
| Seasonal naive | Reuses the corresponding month one year earlier |
| Damped exponential smoothing | Fits separate nonseasonal additive damped trends |

A baseline can win. Around three years of history provides limited support for complex seasonal models. Fitting/convergence failures are recorded in `failed_candidates.csv`. The seasonal baseline supports one through twelve forecast months, including a complete twelve-month seasonal block.

## Evaluation design

The last three observed months form the holdout. Earlier history supplies rolling origins with at least 24 training months and a three-month horizon. Lowest rolling late-count MAE selects the candidate, with eligible-volume MAE breaking ties. Pre-test predictions also supply paired calibration errors by horizon.

The method and uncertainty rules stay fixed during holdout evaluation. The selected point component is then fitted to all included history for the projection beyond the cutoff. Holdout performance does not trigger candidate reselection.

Rolling ranking evaluates unadjusted point components. Final projections incorporate a predefined empirical error adjustment, and holdout metrics evaluate that adjusted projection and adjusted baselines. Overlapping origins produce correlated errors; three holdout months provide limited evidence of long-run accuracy.

| Metric | Meaning |
|---|---|
| Late-count/eligible-volume MAE | Mean absolute error in orders |
| Late-rate MAE | Mean absolute rate error; 0.01 equals one percentage point |
| RMSE | Error measure with greater weight on large deviations |
| Empirical coverage | Share of held-out outcomes inside an approximate range |

## Empirical uncertainty

Paired log-volume/logit-rate residuals are resampled separately by horizon with seed 42. Each simulated pair yields a late count no greater than eligible volume. At least four pairs are required per horizon.

The 10th/90th percentiles define an approximate 80% marginal range; the 2.5th/97.5th define an approximate 95% range. One quantile calculation handles all three series. Limited residual history, overlapping origins, structural change, and unmodeled parameter uncertainty prevent nominal coverage guarantees.

Point estimates use median simulated volume and median simulated rate, with late count equal to their product. That product can differ from median simulated late count. Exports retain decimals. Multi-month rates are volume-weighted, and summed monthly interval endpoints do not define a valid combined interval.

## Recorded result

The selected PostgreSQL-labeled run is `20261019T052941808610Z`. Rolling validation selected `seasonal_naive_12`. On the November 2017-January 2018 holdout, its late-count MAE was **214.98 orders**, compared with **19.38** for the last-month baseline. Its approximate 95% late-count ranges covered none of the three outcomes.

Artifacts retain `holdout_underperformance_demo_only`. This result identifies a limitation under the predefined evaluation. Recent volume changes are observed; their business cause is unverified. A revised design requires additional evaluation evidence.

## Output contract

Each run receives a new `outputs/forecasting/<run_id>/` directory.

| File | Content |
|---|---|
| `monthly_history.csv`, `population_audit.csv` | Observed series and population counts |
| `rolling_validation_metrics.csv` | Candidate ranking |
| `rolling_validation_predictions.csv` | Origin/horizon predictions and residuals |
| `failed_candidates.csv` | Rejected candidate details |
| `final_holdout_metrics.csv`, `final_holdout_predictions.csv` | Fixed-method evaluation and baseline comparisons |
| `monthly_late_forecast.csv` | Three projections, bounds, and readiness fields |
| `powerbi_monthly_forecast.csv` | Actuals and forecasts with explicit record types |
| `monthly_forecast.png` | Volume, late-count, and late-rate chart |
| `forecast_manifest.json` | Source fingerprint, dates, method, versions, and limitations |

Notebook 05 reads PostgreSQL analytics explicitly. Optional publication is disabled by default and transactionally creates `ml.monthly_late_forecasts` and `ml.monthly_forecast_metrics`, refusing existing targets and reconciling counts. CSV-based validation stays separately labeled under `outputs/forecast_validation/`.

## Reporting interpretation

Counts and rates use separate scales. Source cutoff, population, selected method, holdout error, readiness, and approximate uncertainty define the context. Higher late volume can reflect order growth without a worse late rate. Staffing requires review-time assumptions; avoided delays require intervention evidence. Neither quantity is observed in this dataset.
