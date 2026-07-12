"""Integration test harness: real PostgreSQL + Redis via testcontainers.

The schema is created by running the actual Alembic migrations (never
create_all), so these tests also prove the migrations work.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from modelhub.features import FEATURE_NAMES
from modelhub.models import ModelStatus, ModelVersion, Prediction, Variant
from modelhub.monitoring.psi import build_reference

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ARTIFACT = REPO_ROOT / "tests" / "fixtures" / "sample_model.joblib"
ADMIN_KEY = "test-admin-key"

# Reference distribution all seeded models share: every feature ~ N(0, 1).
_rng = np.random.default_rng(1234)
REFERENCE_DISTRIBUTION = {
    name: build_reference(_rng.normal(0.0, 1.0, size=5_000)) for name in FEATURE_NAMES
}


def sample_features(rng: np.random.Generator, shift: float = 0.0) -> dict[str, float]:
    """One live feature dict drawn from the reference distribution (optionally shifted)."""
    return {name: float(rng.normal(shift, 1.0)) for name in FEATURE_NAMES}


@pytest.fixture(scope="session")
def app_env(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[None]:
    with (
        PostgresContainer("postgres:16-alpine", driver="asyncpg") as pg,
        RedisContainer("redis:7-alpine") as rd,
    ):
        os.environ["MODELHUB_DATABASE_URL"] = pg.get_connection_url()
        os.environ["MODELHUB_REDIS_URL"] = (
            f"redis://{rd.get_container_host_ip()}:{rd.get_exposed_port(6379)}/0"
        )
        os.environ["MODELHUB_ADMIN_API_KEY"] = ADMIN_KEY
        os.environ["MODELHUB_MAX_WAIT_MS"] = "25"
        os.environ["MODELHUB_ARTIFACT_DIR"] = str(tmp_path_factory.mktemp("artifacts"))

        from modelhub.config import get_settings

        get_settings.cache_clear()

        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=REPO_ROOT,
            check=True,
            env=os.environ.copy(),
        )
        yield


@asynccontextmanager
async def db_session() -> AsyncIterator[AsyncSession]:
    """Fresh engine per use — safe across pytest-asyncio's per-test event loops."""
    engine = create_async_engine(os.environ["MODELHUB_DATABASE_URL"])
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            async with session.begin():
                yield session
    finally:
        await engine.dispose()


@pytest.fixture
async def clean_db(app_env: None) -> AsyncIterator[None]:
    async with db_session() as session:
        await session.execute(text("TRUNCATE predictions, drift_metrics, models CASCADE"))
    yield
    # the app's global engine is bound to this test's event loop — drop it
    from modelhub.db.session import dispose_engine

    await dispose_engine()


async def seed_model(
    status: ModelStatus,
    version: str = "v1",
    name: str = "recipe-ranker",
    promoted_at: datetime | None = None,
    reference: dict[str, Any] | None = None,
) -> uuid.UUID:
    async with db_session() as session:
        row = ModelVersion(
            name=name,
            version=version,
            status=status,
            artifact_uri=str(FIXTURE_ARTIFACT),
            metrics={"rmse": 0.1, "r2": 0.9},
            reference_distribution=reference or REFERENCE_DISTRIBUTION,
            trained_at=datetime.now(UTC),
            promoted_at=promoted_at,
        )
        session.add(row)
        await session.flush()
        return row.id


async def seed_predictions(
    model_id: uuid.UUID, feature_dicts: list[dict[str, float]], variant: Variant = Variant.PRODUCTION
) -> None:
    async with db_session() as session:
        session.add_all(
            Prediction(
                model_id=model_id,
                request_id=uuid.uuid4(),
                input_features=features,
                prediction={"score": 0.5},
                latency_ms=1.0,
                batch_size=1,
                variant=variant,
            )
            for features in feature_dicts
        )


@asynccontextmanager
async def api_client() -> AsyncIterator[httpx.AsyncClient]:
    """App with real lifespan (models loaded, batchers running) on this test's loop."""
    from modelhub.main import create_app

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


async def eventually(
    check: Callable[[], Awaitable[bool]], attempts: int = 40, delay: float = 0.05
) -> bool:
    """Poll an async condition (background tasks land shortly after the response)."""
    for _ in range(attempts):
        if await check():
            return True
        await asyncio.sleep(delay)
    return False
