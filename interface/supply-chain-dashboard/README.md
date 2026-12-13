# Supply Chain Insights

The dashboard presents four analytical views using plain HTML, CSS, and JavaScript. SVG charts and a local snapshot keep it independent of frontend dependencies and a live database connection. The snapshot contains aggregates and a small historical order-risk table, excluding customer information.

## Snapshot and runtime

`prepare_data.py` assembles selected descriptive outputs, classifier predictions, forecasts, and capacity scenarios. Distinct-order regional summaries reconcile against stored counts. Risk summaries retain their historical test population and model version.

The snapshot command, from the project root, is:

```powershell
.venv/Scripts/python.exe interface/supply-chain-dashboard/prepare_data.py
```

A local HTTP server serves the static files at `http://127.0.0.1:8765`:

```powershell
.venv/Scripts/python.exe -m http.server 8765 --directory interface/supply-chain-dashboard/dist --bind 127.0.0.1
```

## Filter and export behavior

The overview period selector filters monthly volume. Risk market filters apply to held-out results. Review capacity selects one of four precomputed comparisons. Each view exports its monthly orders, regional summary, risk bands, or selected policies.

The footer identifies sources and population definitions. Forecasts project February-April 2018 from the historical cutoff and retain the readiness limitation. Review capture measures prioritization rather than prevented delays or financial savings.
