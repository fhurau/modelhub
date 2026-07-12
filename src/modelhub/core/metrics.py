"""ML-specific Prometheus metrics (request metrics come from the instrumentator)."""

from prometheus_client import Counter, Gauge, Histogram

BATCH_SIZE = Histogram(
    "modelhub_batch_size",
    "Micro-batch size each request was served in",
    buckets=(1, 2, 4, 8, 16, 32, 64, 128),
)

PREDICTIONS_TOTAL = Counter(
    "modelhub_predictions_total",
    "Predictions served, by model version and variant",
    labelnames=("model_version", "variant"),
)

DRIFT_PSI = Gauge(
    "modelhub_drift_psi",
    "Latest PSI drift score per feature per active model",
    labelnames=("model_name", "model_version", "feature"),
)
