"""Model lifecycle state transitions: promote (staging->canary->production) and rollback."""

from datetime import UTC, datetime

import pytest

from modelhub.models import ModelStatus

from .conftest import ADMIN_KEY, api_client
from .conftest import seed_model as seed

pytestmark = pytest.mark.integration

AUTH = {"X-API-Key": ADMIN_KEY}


async def test_full_promote_then_rollback_cycle(clean_db: None) -> None:  # noqa: F811
    v1 = await seed(ModelStatus.PRODUCTION, "v1", promoted_at=datetime.now(UTC))
    v2 = await seed(ModelStatus.STAGING, "v2")

    async with api_client() as client:
        # staging -> canary
        resp = await client.post(f"/admin/models/{v2}/promote", headers=AUTH)
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "canary"

        # canary -> production (v1 archived)
        resp = await client.post(f"/admin/models/{v2}/promote", headers=AUTH)
        assert resp.status_code == 200
        assert resp.json()["status"] == "production"

        statuses = {m["version"]: m["status"] for m in (await client.get("/models")).json()}
        assert statuses == {"v1": "archived", "v2": "production"}

        # rollback: v1 restored, v2 archived — no data loss
        resp = await client.post(f"/admin/models/{v2}/rollback", headers=AUTH)
        assert resp.status_code == 200
        assert resp.json()["version"] == "v1"
        assert resp.json()["status"] == "production"

        models = (await client.get("/models")).json()
        statuses = {m["version"]: m["status"] for m in models}
        assert statuses == {"v1": "production", "v2": "archived"}
        assert all(m["metrics"] for m in models)  # registry rows intact

        # after rollback the API serves v1 again
        from .conftest import sample_features

        import numpy as np

        features = sample_features(np.random.default_rng(3))
        resp = await client.post(
            "/predict",
            json={
                "user_features": {k: v for k, v in features.items() if k.startswith("user_")},
                "recipe_features": {k: v for k, v in features.items() if k.startswith("recipe_")},
            },
        )
        assert resp.status_code == 200
        assert resp.json()["model_version"] == "v1"


async def test_admin_endpoints_require_api_key(clean_db: None) -> None:  # noqa: F811
    v1 = await seed(ModelStatus.STAGING, "v1")
    async with api_client() as client:
        no_key = await client.post(f"/admin/models/{v1}/promote")
        assert no_key.status_code == 401
        assert no_key.json()["error_code"] == "unauthorized"

        wrong_key = await client.post(
            f"/admin/models/{v1}/promote", headers={"X-API-Key": "wrong"}
        )
        assert wrong_key.status_code == 401


async def test_invalid_transitions_are_rejected(clean_db: None) -> None:  # noqa: F811
    archived = await seed(ModelStatus.ARCHIVED, "v0")
    prod = await seed(ModelStatus.PRODUCTION, "v1")  # no prior promoted version exists

    async with api_client() as client:
        resp = await client.post(f"/admin/models/{archived}/promote", headers=AUTH)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == "invalid_transition"

        resp = await client.post(f"/admin/models/{prod}/rollback", headers=AUTH)
        assert resp.status_code == 409  # nothing to roll back to

        import uuid

        resp = await client.post(f"/admin/models/{uuid.uuid4()}/promote", headers=AUTH)
        assert resp.status_code == 404
        assert resp.json()["error_code"] == "model_not_found"


async def test_only_one_canary_at_a_time(clean_db: None) -> None:  # noqa: F811
    await seed(ModelStatus.CANARY, "v2")
    v3 = await seed(ModelStatus.STAGING, "v3")
    async with api_client() as client:
        resp = await client.post(f"/admin/models/{v3}/promote", headers=AUTH)
        assert resp.status_code == 409
        assert "canary is already active" in resp.json()["detail"]
