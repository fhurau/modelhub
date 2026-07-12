"""End-to-end drift detection: inject a deliberately shifted live distribution and
assert the drift job flags it, records it, alerts Sentry, and exposes it via /drift.

This is the test that proves the monitoring works rather than just existing.
"""

import numpy as np
import pytest
from sqlalchemy import select

import modelhub.monitoring.drift_job as drift_job
from modelhub.models import DriftMetric, ModelStatus
from modelhub.monitoring.drift_job import run_drift_check

from .conftest import api_client, db_session, sample_features, seed_predictions
from .conftest import seed_model as seed

pytestmark = pytest.mark.integration


async def test_shifted_distribution_triggers_drift_and_sentry(  # noqa: F811
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []
    monkeypatch.setattr(
        drift_job.sentry_sdk,
        "capture_message",
        lambda message, level=None: captured.append(message),
    )

    rng = np.random.default_rng(5)
    model_id = await seed(ModelStatus.PRODUCTION, "v1")
    # live inputs shifted 3 sigma away from the N(0,1) reference
    await seed_predictions(model_id, [sample_features(rng, shift=3.0) for _ in range(300)])

    await run_drift_check()

    async with db_session() as session:
        metrics = (
            (await session.execute(select(DriftMetric).where(DriftMetric.model_id == model_id)))
            .scalars()
            .all()
        )
    assert metrics, "drift job wrote no metrics"
    assert all(m.is_drifted for m in metrics), [
        (m.feature_name, m.psi_score) for m in metrics
    ]
    assert all(m.psi_score > 0.25 for m in metrics)
    assert captured, "no Sentry warning was sent for drifted features"

    # and the drift status is visible through the API
    async with api_client() as client:
        resp = await client.get("/drift")
        assert resp.status_code == 200
        (status,) = resp.json()
        assert status["model_version"] == "v1"
        assert len(status["metrics"]) == len(metrics)
        assert all(m["is_drifted"] for m in status["metrics"])


async def test_matching_distribution_does_not_flag_drift(  # noqa: F811
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []
    monkeypatch.setattr(
        drift_job.sentry_sdk,
        "capture_message",
        lambda message, level=None: captured.append(message),
    )

    rng = np.random.default_rng(6)
    model_id = await seed(ModelStatus.PRODUCTION, "v1")
    await seed_predictions(model_id, [sample_features(rng, shift=0.0) for _ in range(300)])

    await run_drift_check()

    async with db_session() as session:
        metrics = (
            (await session.execute(select(DriftMetric).where(DriftMetric.model_id == model_id)))
            .scalars()
            .all()
        )
    assert metrics
    assert not any(m.is_drifted for m in metrics)
    assert not captured


async def test_too_few_samples_skips_quietly(clean_db: None) -> None:  # noqa: F811
    rng = np.random.default_rng(8)
    model_id = await seed(ModelStatus.PRODUCTION, "v1")
    await seed_predictions(model_id, [sample_features(rng) for _ in range(10)])  # < min_samples

    await run_drift_check()

    async with db_session() as session:
        metrics = (
            (await session.execute(select(DriftMetric).where(DriftMetric.model_id == model_id)))
            .scalars()
            .all()
        )
    assert metrics == []
