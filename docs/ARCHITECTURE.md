# Architecture

```mermaid
flowchart LR
    subgraph Offline
        T[Training Script<br/>train.py]
    end

    subgraph Registry
        DB[(PostgreSQL<br/>models, predictions, drift_metrics)]
        S3[(S3 / local volume<br/>model artifacts)]
    end

    subgraph Serving
        API[FastAPI Service<br/>ECS Fargate + ALB]
        MB[Micro-Batcher<br/>asyncio queue]
        FS[(Redis<br/>feature store)]
    end

    subgraph Monitoring
        DR[Drift Monitor<br/>APScheduler job]
        Prom[Prometheus]
        Graf[Grafana]
        Sentry[Sentry]
    end

    T -->|register version| DB
    T -->|upload artifact| S3
    API -->|load active models| S3
    API -->|register/promote/rollback| DB
    API --> MB
    MB -->|batched predict| API
    API --> FS
    API -->|log every prediction| DB
    DR -->|read recent predictions| DB
    DR -->|write drift score| DB
    API -.metrics.-> Prom
    Prom --> Graf
    API -.errors.-> Sentry
```

> **Note:** the AWS-shaped parts of this diagram (ECS Fargate, ALB, S3) are the *target
> production design*, documented in `infra/terraform/` and validated — never applied — by CI.
> What local development runs is `docker compose up` (API + PostgreSQL + Redis + Prometheus +
> Grafana), and what CI deploys is the same containers on a throwaway local kind cluster.
> No AWS account is involved anywhere.

## Request flow (`POST /predict`)

1. **Feature resolution** — features arrive inline or as entity IDs (`user_id`, `recipe_id`)
   resolved against the Redis feature store (`features:user:<id>` / `features:recipe:<id>`).
   The canonical feature order lives in one place (`modelhub/features.py`) shared by training
   and serving, so the two can never silently diverge.
2. **Canary routing** — per request, the router picks `canary` with the configured probability
   (default 10%) when a canary is active, otherwise `production`.
3. **Micro-batching** — the request's feature vector goes onto an in-process `asyncio.Queue`
   (one batcher per variant, so a batch never mixes models). The batcher flushes at
   `max_batch_size` (32) or after `max_wait_ms` (10 ms), whichever comes first, runs **one**
   `predict()` for the whole batch in a worker thread, and resolves each caller's future
   individually. Same strategy as NVIDIA Triton's dynamic batching, in plain asyncio.
4. **Response** — always includes `model_version`, `variant`, `batch_size`, `latency_ms`.
5. **Write-behind logging** — a background task writes the full prediction record (features,
   score, latency, batch size, variant) to PostgreSQL. Log failures never fail the request.

## Model lifecycle

```
train.py ──> staging ──promote──> canary ──promote──> production
                                                        │   ▲
                                              (previous │   │ rollback restores the most
                                               becomes  ▼   │ recently promoted archived
                                                     archived ┘ version)
```

- Only one canary per model name at a time (enforced with 409 otherwise).
- Promoting a canary archives the current production model *without deleting anything* —
  rollback flips the previous version back to production.
- After every transition the in-memory model loader refreshes, so serving picks up the new
  active set without a restart. Artifacts are cached by URI; a rollback to a previously
  loaded version reloads from memory, not disk.

## Drift detection

A scheduled APScheduler job (default 15 min) reads recent predictions per active model,
computes per-feature PSI against the reference distribution stored on the model row at
training time, writes `drift_metrics`, updates the `modelhub_drift_psi` Prometheus gauge,
and on threshold breach logs a structured warning and sends a Sentry event.
See [DRIFT.md](DRIFT.md).

## Key design decisions

- **One batcher per variant** — a micro-batch must be homogeneous in model; routing happens
  before batching.
- **Reference distribution on the model row** — drift baselines are immutable properties of a
  trained model version, so they travel with it through promote/rollback.
- **Prediction log as the single source** — the same table serves auditability and drift
  detection; no second pipeline to keep consistent.
- **Alembic-only schema** — the app never calls `create_all()`; integration tests run the real
  migrations, so migrations are tested by construction.
- **Registry rows are never deleted by lifecycle operations** — archived versions are the
  rollback history.
