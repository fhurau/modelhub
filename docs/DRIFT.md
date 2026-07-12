# Drift Detection: Methodology

## Why monitor input drift

A serving model can keep returning confident scores long after the world it was trained on
has changed — traffic mix shifts, a new client sends different feature scales, upstream
pipelines change units. Output metrics won't tell you (there are no labels at serving time);
**input distribution drift** is the early warning.

## Population Stability Index (PSI)

For each numeric feature we compare the live distribution (recent prediction log) against the
**reference distribution** captured from the training data and stored on the model version:

```
PSI = Σᵢ (actualᵢ − expectedᵢ) · ln(actualᵢ / expectedᵢ)
```

over shared bins *i*, where `expected` is the training-time proportion per bin and `actual`
the live proportion. This equals `KL(actual‖expected) + KL(expected‖actual)`, hence PSI ≥ 0
with equality iff the distributions match — properties verified in
`tests/unit/test_psi.py` with Hypothesis property-based tests rather than hand-picked cases.

Implementation details (`modelhub/monitoring/psi.py`):

- **Bins**: 10 quantile (equal-frequency) bins computed on training data — robust to skewed
  features; duplicate edges from discrete features are collapsed.
- **Out-of-range live values** are clipped into the outermost bins, so mass moving past the
  training range still registers as drift.
- **Empty bins** are floored at ε = 1e-4 before normalization so the log never sees zero.

## Thresholds (standard interpretation)

| PSI | Interpretation | Action |
|---|---|---|
| < 0.1 | no significant change | none |
| 0.1 – 0.25 | moderate shift | watch; consider retraining soon |
| > 0.25 | significant drift | `is_drifted = true`, structured warning + Sentry event; investigate/retrain/rollback |

## The job

- Runs in-process via APScheduler every `MODELHUB_DRIFT_INTERVAL_MINUTES` (default 15).
- Scope: every active (production/canary) model; features from its own
  `reference_distribution`; live values from its prediction log within
  `MODELHUB_DRIFT_LOOKBACK_HOURS` (default 24, capped at 10,000 rows).
- Skips (with a structured log) when fewer than `MODELHUB_DRIFT_MIN_SAMPLES` (default 100)
  recent predictions exist — PSI on a handful of points is noise.
- Writes one `drift_metrics` row per feature per run; `GET /drift` returns the latest per
  feature; `modelhub_drift_psi` exposes it to Prometheus.

## Reading `/drift` output

- All features `ok`: inputs match training. Nothing to do.
- One feature drifted, others `ok`: usually an upstream data change (units, defaults, a new
  client) rather than genuine population shift — check the producer first.
- Several features drifted at once: the population itself moved; retrain on fresh data and
  roll out through canary as usual.

This is exactly what the demo shows: after 300 deliberately shifted requests the three user
features report PSI ≈ 0.85–1.06 (`DRIFTED`) while the untouched recipe features stay at
PSI ≈ 0.02 (`ok`).
