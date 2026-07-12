# API Reference

Interactive OpenAPI docs are auto-generated at **http://localhost:8000/docs**
(and `/openapi.json`). This page is the short version.

All errors use one format:

```json
{ "detail": "human-readable message", "error_code": "machine_readable_code" }
```

| Code | Meaning |
|---|---|
| `validation_error` | request body failed schema validation (422) |
| `invalid_features` | a required model feature is missing (422) |
| `features_not_found` | no precomputed features for that entity id (404) |
| `model_not_found` | unknown model id (404) |
| `invalid_transition` | promote/rollback not allowed from the current status (409) |
| `no_active_model` | no production model loaded (503) |
| `unauthorized` | missing/wrong `X-API-Key` (401) |

## POST /predict (public)

Features come inline, from the feature store by entity id, or mixed (inline wins):

```json
{
  "user_id": "u-42",
  "recipe_id": "r-7",
  "user_features": { "user_avg_session_min": 22.5, "user_recipes_per_week": 6, "user_cuisine_match": 0.7 },
  "recipe_features": { "recipe_num_ingredients": 9, "recipe_prep_minutes": 25, "recipe_popularity": 0.6 }
}
```

Response — every prediction tells you exactly which model served it:

```json
{
  "request_id": "9be0…",
  "score": 0.7312,
  "model_name": "recipe-ranker",
  "model_version": "v1",
  "variant": "production",
  "batch_size": 17,
  "latency_ms": 12.4
}
```

## GET /models (public)

All registered versions with status (`staging` | `canary` | `production` | `archived`),
offline metrics, artifact URI, timestamps.

## POST /admin/models/{id}/promote (X-API-Key)

`staging → canary` (only if no other canary is active) or `canary → production`
(current production is archived, `promoted_at` set).

## POST /admin/models/{id}/rollback (X-API-Key)

`{id}` must be the **current production** model. It is archived and the most recently
promoted archived version returns to production.

## GET /drift (public)

Latest PSI per feature for each active (production/canary) model:

```json
[{
  "model_id": "…", "model_name": "recipe-ranker", "model_version": "v1",
  "metrics": [
    { "feature_name": "user_avg_session_min", "psi_score": 1.06, "is_drifted": true, "computed_at": "…" }
  ]
}]
```

## GET /health (public)

`200` when DB reachable, Redis reachable, and at least one production model is loaded;
`503` with per-check booleans otherwise.

## GET /metrics (public)

Prometheus format. Beyond standard request metrics:
`modelhub_batch_size` (histogram), `modelhub_predictions_total{model_version,variant}`,
`modelhub_drift_psi{model_name,model_version,feature}`.
