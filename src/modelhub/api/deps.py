"""FastAPI dependency injection: DB session, serving state, auth."""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from modelhub.db.session import get_session_factory
from modelhub.models import Variant
from modelhub.serving.canary_router import CanaryRouter
from modelhub.serving.feature_store import FeatureStore
from modelhub.serving.micro_batcher import MicroBatcher
from modelhub.serving.model_loader import ModelLoader


@dataclass
class ServingState:
    """Everything the serving path needs, assembled once at startup."""

    loader: ModelLoader
    router: CanaryRouter
    feature_store: FeatureStore
    batchers: dict[Variant, MicroBatcher[list[float], float]]


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session


def get_serving_state(request: Request) -> ServingState:
    state: ServingState = request.app.state.serving
    return state
