"""Scheduled drift detection: PSI per feature per active model, written to drift_metrics."""

from datetime import UTC, datetime, timedelta

import numpy as np
import sentry_sdk
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelhub.config import Settings, get_settings
from modelhub.core import metrics as prom
from modelhub.core.logging import get_logger
from modelhub.db.session import session_scope
from modelhub.models import DriftMetric, ModelStatus, ModelVersion, Prediction
from modelhub.monitoring.psi import compute_feature_psi

log = get_logger(__name__)

_MAX_SAMPLES = 10_000


async def check_model_drift(
    session: AsyncSession, model: ModelVersion, settings: Settings
) -> list[DriftMetric]:
    """Compute PSI for every feature of one model from its recent prediction log."""
    cutoff = datetime.now(UTC) - timedelta(hours=settings.drift_lookback_hours)
    rows = await session.execute(
        select(Prediction.input_features)
        .where(Prediction.model_id == model.id, Prediction.created_at >= cutoff)
        .order_by(Prediction.created_at.desc())
        .limit(_MAX_SAMPLES)
    )
    feature_dicts = [r[0] for r in rows.all()]
    if len(feature_dicts) < settings.drift_min_samples:
        log.info(
            "drift check skipped: not enough recent predictions",
            model=model.name,
            version=model.version,
            samples=len(feature_dicts),
            required=settings.drift_min_samples,
        )
        return []

    results: list[DriftMetric] = []
    for feature_name, reference in model.reference_distribution.items():
        values = np.asarray(
            [f[feature_name] for f in feature_dicts if feature_name in f], dtype=np.float64
        )
        if values.size == 0:
            continue
        psi_score = compute_feature_psi(reference, values)
        drifted = psi_score > settings.drift_psi_threshold
        metric = DriftMetric(
            model_id=model.id,
            feature_name=feature_name,
            psi_score=psi_score,
            is_drifted=drifted,
            computed_at=datetime.now(UTC),
        )
        session.add(metric)
        results.append(metric)
        prom.DRIFT_PSI.labels(
            model_name=model.name, model_version=model.version, feature=feature_name
        ).set(psi_score)
        if drifted:
            log.warning(
                "feature drift detected",
                model=model.name,
                version=model.version,
                feature=feature_name,
                psi=round(psi_score, 4),
                threshold=settings.drift_psi_threshold,
            )
            sentry_sdk.capture_message(
                f"drift detected: {model.name} {model.version} feature '{feature_name}' "
                f"PSI={psi_score:.4f} exceeds threshold {settings.drift_psi_threshold}",
                level="warning",
            )
    return results


async def run_drift_check() -> None:
    """One scheduled run over all active (production/canary) models."""
    settings = get_settings()
    async with session_scope() as session:
        active = (
            (
                await session.execute(
                    select(ModelVersion).where(
                        ModelVersion.status.in_([ModelStatus.PRODUCTION, ModelStatus.CANARY])
                    )
                )
            )
            .scalars()
            .all()
        )
        for model in active:
            await check_model_drift(session, model, settings)
    log.info("drift check complete", models_checked=len(active))


def create_drift_scheduler(settings: Settings) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        run_drift_check,
        trigger="interval",
        minutes=settings.drift_interval_minutes,
        id="drift-check",
        max_instances=1,
        coalesce=True,
    )
    return scheduler
