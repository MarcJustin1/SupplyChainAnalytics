# Optimization and verification record

**Recorded:** December 12, 2026. The changes reduce repeated aggregation, sorting, inference, and large temporary allocations while retaining the analytical design. Project notes now explain methods, decisions, and findings in a consistent analytical voice.

## Implementation changes

Order preparation selects only relevant columns, reuses an order grouping, and replaces Python callbacks with native reductions. Missing basket totals remain missing through `min_count=1`. Deterministic category tie-breaking and retrospective eligibility rules remain part of the feature contract.

Daily capacity evaluation sorts once per policy and selects rows by grouped daily limits. Population totals are calculated once. Empty inputs, missing keys/dates, invalid probabilities, nonbinary targets, and invalid capacities now fail explicitly.

Candidate validation probabilities are cached for model/threshold selection. Threshold-independent metrics are reused across the predefined grid. Model selection, maturity gaps, training-only preprocessing, and final test separation retain their existing definitions.

Source-file hashing uses bounded reads. CSV fingerprints stream UTF-8 serialization without retaining the whole serialized frame. Quality issue extraction uses flagged row/check positions rather than stacking every combination, and correctly handles repeated source index labels.

Forecast interval percentiles are calculated together for the three series. The seasonal baseline now handles its full supported twelve-month horizon. The web dashboard reuses number formatters across rendered values.

## Local timing evidence

| Operation | Original | Updated | Comparison |
|---|---:|---:|---|
| Order preparation, 180,519 items | 9.89 s | 1.39 s | Medians of three runs; about 7.1 times faster |
| Capacity-10 evaluation, 10,609 predictions | 0.717 s | 0.066 s | Single paired run; about 10.9 times faster |
| Full CSV cleaning | 31.02 s | 27.68 s | Single paired run |
| Full staging-frame cleaning | 26.78 s | 23.70 s | Single paired run |

These are observations from the local environment rather than production throughput guarantees. Timing samples are recorded under `outputs/code_validation/20261212/`.

## Numerical precision and provenance

Native grouped sums accumulate floating-point values differently from per-group Python reductions. Among eligible orders, 6,102 basket sales sums differ in their final binary digits, with a maximum absolute difference of approximately `4.55e-13`. This changes the serialized feature fingerprint for a newly generated model run. Streaming hashing itself matches the prior CSV representation byte for byte for identical frame values.

The selected model, validation-selected threshold, final test probabilities, and decisions agree with the preserved implementation. Intermediate candidate metrics agree within numerical precision; the largest observed candidate-validation Brier difference is approximately `4.27e-13`. Run IDs differ by design. New fingerprints correctly identify the actual serialized feature values.

## Verification evidence

Sixteen regression tests cover basket totals, missing-value semantics, deterministic category/queue ties, eligibility, chronological embargoes, invalid inputs, forecast horizons, uncertainty coherence, threshold metrics, source hashes, and issue identifiers with repeated source indices.

Full-dataset cleaning comparisons passed in both CSV and staging modes. Cleaned frames, audit report bytes, and cleaning manifests match the original implementation. Order features/population counts and daily policy outputs match within documented numerical precision at capacities 1, 5, 10, 20, 100, and 10,000. All four forecasting methods retain their three-month rolling outputs and seeded uncertainty summaries.

The complete original and updated classifier experiments were compared independently. Their CSV artifacts agree within numerical precision after normalizing run identifiers. Final selected-model probabilities and decisions match exactly. The new feature fingerprint was verified against its serialized inputs.

All six maintained notebooks and the historical offline notebook have valid schemas and parseable Python cells. JavaScript syntax, the existing four-view dashboard runtime checks at three simulated widths, and installed dependency checks pass. Browser layout, live PostgreSQL contents, and Power BI rendering remain outside this validation.

The regression command is `.venv/Scripts/python.exe -m unittest discover -s tests -v`. Original source, notebooks, and notes are preserved in `.project-backups/20261212_optimization/`. Historical model/forecast runs retain their original artifacts and provenance.
