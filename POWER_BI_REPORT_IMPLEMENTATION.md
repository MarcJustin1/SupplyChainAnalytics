# Power BI report specification

The design presents commercial performance, delivery associations, order-level risk, monthly projections, and review-capacity comparisons in four pages. This specification describes the intended model and presentation; it does not establish the current rendered state of a PBIX file.

## Source selection and grain

The selected classifier and forecast manifests identify PostgreSQL analytics as their source. Review scenarios retain the classifier run provenance.

| Report table | Selected artifact | Grain |
|---|---|---|
| Source fact | `DataCoSupplyChainDataset` in the existing PBIX design | Order item |
| `Predictions` | `outputs/predictive/20261018T092252537290Z/historical_test_predictions.csv` | Held-out eligible order |
| `Risk Summary` | Same predictive run, `risk_group_summary.csv` | Display band |
| `Model Metrics` | Same predictive run, `test_metrics.csv` | Model/test evaluation |
| `Monthly Forecast` | `outputs/forecasting/20261019T052941808610Z/powerbi_monthly_forecast.csv` | Month and record type |
| `Policy Summary` | Selected predictive run, `prescriptive/capacity_10/policy_summary.csv` | Policy at capacity 10 |
| `Capacity Sensitivity` | Same scenario, `capacity_sensitivity.csv` | Policy and daily capacity |

The initial design leaves analytical tables disconnected because their grains/populations differ. Raw-item relationships could multiply prediction counts or create partial filtering that looks like full-population coverage. Order IDs need compatible types for later joins; dates use Date/Time, monthly periods use Date, counts use whole numbers, and probabilities/metrics use decimals. Predicted decisions are Boolean.

`powerbi_measures.dax` defines report calculations. Sales/profit measures retain source definitions, with unresolved currency/profit-grain interpretation. Offline validation folders represent a separate source from the selected report runs.

## Page composition

| Page | Purpose | Principal visuals |
|---|---|---|
| **1 Descriptive** | Commercial scale and mix | Sales/profit/order/customer cards, monthly sales, market ranking, category contribution, segment sales |
| **2 Diagnostic** | Delivery concentrations and associations | Distinct late orders, late rate, shipping variance, mode outcomes, regional rates, mode-region matrix, discount/profit scatter |
| **3 Predictive** | Historical order risk and monthly projection | Model/baseline metrics, risk-band outcomes, actual/forecast chart, high-risk historical-order table |
| **4 Prescriptive** | Review allocation under capacity | Equal-capacity policy comparison, reviewed late orders, precision, capture rate, sensitivity |

Descriptive slicers cover date, market, and segment. Diagnostic comparisons cover mode, market, and region. Predictive filters apply to the relevant analytical table; disconnected aggregates do not inherit unrelated fact-table filters automatically.

## Predictive interpretation

The selected classifier is `random_forest`, evaluated on 10,609 historical eligible test orders. Stored test average precision is 0.853 and ROC-AUC is 0.774, against prevalence-baseline values of 0.577 and 0.500. These describe the held-out period rather than production accuracy.

Bins are Low <=33%, Medium >33% to 66%, and High >66%. They summarize individual probabilities and remain distinct from the validation-selected threshold of approximately 0.40. One high-risk order does not imply equal probability for every order.

The February-April 2018 projections are historical demonstrations. The selected forecast's holdout MAE of 214.98 late orders exceeded the last-month baseline's 19.38. Forecast visuals retain this readiness context.

## Capacity result

At 10 reviews/day, both policies reviewed 1,700 orders. Risk ranking captured 1,634 historically late orders, compared with 911 by arrival order. Review precision was 96.1% versus 53.6%, and late capture was 26.7% versus 14.9%.

The comparison assumes the full daily queue is available before allocation. Intervention effects, prevented delays, and financial savings are unobserved. Associated sales do not measure recoverable revenue.

## Visual system and acceptance criteria

The specification uses a 16:9 canvas, 16 px margins, aligned cards, and consistent title sizes. `supply_chain_portfolio_theme.json` defines background `#F8FAFC`, navy `#0F172A`, teal `#14B8A6`, blue `#3B82F6`, amber `#F59E0B`, red `#EF4444`, and gray `#64748B`. Risk colors map Low to teal, Medium to amber, and High to red.

Acceptance depends on source reconciliation, distinct-order delivery counts, visible population/run context, forecast readiness, equal-capacity comparisons, and exclusion of credentials/precise personal details from visuals. These criteria remain separate from evidence of a completed Power BI inspection.
