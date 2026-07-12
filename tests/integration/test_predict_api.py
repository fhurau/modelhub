"""Full /predict flow against real PostgreSQL and Redis."""

import asyncio

import numpy as np
import pytest
from sqlalchemy import func, select

from modelhub.models import ModelStatus, Prediction
from modelhub.serving.feature_store import FeatureStore

from .conftest import api_client, db_session, eventually, sample_features
from .conftest import seed_model as seed

pytestmark = pytest.mark.integration

rng = np.random.default_rng(99)


async def test_predict_with_inline_features(clean_db: None) -> None:  # noqa: F811
    model_id = await seed(ModelStatus.PRODUCTION, "v1")
    features = sample_features(rng)
    user = {k: v for k, v in features.items() if k.startswith("user_")}
    recipe = {k: v for k, v in features.items() if k.startswith("recipe_")}

    async with api_client() as client:
        resp = await client.post(
            "/predict", json={"user_features": user, "recipe_features": recipe}
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["model_version"] == "v1"
        assert body["variant"] == "production"
        assert body["batch_size"] >= 1
        assert isinstance(body["score"], float)

        async def logged() -> bool:
            async with db_session() as session:
                n = await session.scalar(
                    select(func.count())
                    .select_from(Prediction)
                    .where(Prediction.model_id == model_id)
                )
                return bool(n)

        assert await eventually(logged), "prediction was not written to the log"


async def test_predict_with_feature_store_lookup(clean_db: None) -> None:  # noqa: F811
    await seed(ModelStatus.PRODUCTION, "v1")
    features = sample_features(rng)
    user = {k: v for k, v in features.items() if k.startswith("user_")}
    recipe = {k: v for k, v in features.items() if k.startswith("recipe_")}

    import os

    store = FeatureStore(os.environ["MODELHUB_REDIS_URL"])
    await store.set_features("user", "u-42", user)
    await store.set_features("recipe", "r-7", recipe)
    await store.close()

    async with api_client() as client:
        resp = await client.post("/predict", json={"user_id": "u-42", "recipe_id": "r-7"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["variant"] == "production"


async def test_predict_unknown_entity_returns_error_format(clean_db: None) -> None:  # noqa: F811
    await seed(ModelStatus.PRODUCTION, "v1")
    async with api_client() as client:
        resp = await client.post("/predict", json={"user_id": "nobody", "recipe_id": "nothing"})
        assert resp.status_code == 404
        body = resp.json()
        assert body["error_code"] == "features_not_found"
        assert "detail" in body


async def test_concurrent_requests_are_micro_batched(clean_db: None) -> None:  # noqa: F811
    await seed(ModelStatus.PRODUCTION, "v1")
    features = sample_features(rng)
    user = {k: v for k, v in features.items() if k.startswith("user_")}
    recipe = {k: v for k, v in features.items() if k.startswith("recipe_")}
    payload = {"user_features": user, "recipe_features": recipe}

    async with api_client() as client:
        responses = await asyncio.gather(
            *(client.post("/predict", json=payload) for _ in range(50))
        )
        assert all(r.status_code == 200 for r in responses)
        batch_sizes = [r.json()["batch_size"] for r in responses]
        assert max(batch_sizes) >= 2, f"no request was batched: {batch_sizes}"


async def test_canary_traffic_is_split_and_tagged(clean_db: None) -> None:  # noqa: F811
    await seed(ModelStatus.PRODUCTION, "v1")
    await seed(ModelStatus.CANARY, "v2")
    features = sample_features(rng)
    user = {k: v for k, v in features.items() if k.startswith("user_")}
    recipe = {k: v for k, v in features.items() if k.startswith("recipe_")}
    payload = {"user_features": user, "recipe_features": recipe}

    async with api_client() as client:  # default 10% canary
        responses = [await client.post("/predict", json=payload) for _ in range(200)]
        variants = {r.json()["variant"] for r in responses}
        versions = {r.json()["model_version"] for r in responses}
        assert variants == {"production", "canary"}  # P(all-production) = 0.9^200 ~ 7e-10
        assert versions == {"v1", "v2"}


async def test_health_and_models_endpoints(clean_db: None) -> None:  # noqa: F811
    await seed(ModelStatus.PRODUCTION, "v1")
    async with api_client() as client:
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["checks"] == {
            "database": True,
            "redis": True,
            "production_model_loaded": True,
        }

        models = await client.get("/models")
        assert models.status_code == 200
        assert [m["version"] for m in models.json()] == ["v1"]

        metrics = await client.get("/metrics")
        assert metrics.status_code == 200
        assert "modelhub_batch_size" in metrics.text
