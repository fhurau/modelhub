"""Loads model artifacts for the active (production/canary) versions and caches them in memory."""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

import joblib
import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelhub.core.exceptions import NoActiveModelError
from modelhub.models import ModelStatus, ModelVersion, Variant

_STATUS_TO_VARIANT = {
    ModelStatus.PRODUCTION: Variant.PRODUCTION,
    ModelStatus.CANARY: Variant.CANARY,
}


@dataclass(frozen=True)
class LoadedModel:
    id: uuid.UUID
    name: str
    version: str
    variant: Variant
    reference_distribution: dict[str, Any]
    estimator: Any  # fitted sklearn estimator


class ModelLoader:
    """In-memory registry of the currently active models.

    `refresh()` is called at startup and after every promote/rollback; between
    refreshes the serving path never touches the database or disk.
    """

    def __init__(self) -> None:
        self._active: dict[Variant, LoadedModel] = {}
        self._artifact_cache: dict[str, Any] = {}  # artifact_uri -> estimator

    async def refresh(self, session: AsyncSession) -> None:
        rows = (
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
        active: dict[Variant, LoadedModel] = {}
        for row in rows:
            estimator = self._artifact_cache.get(row.artifact_uri)
            if estimator is None:
                estimator = await asyncio.to_thread(joblib.load, row.artifact_uri)
                self._artifact_cache[row.artifact_uri] = estimator
            variant = _STATUS_TO_VARIANT[row.status]
            active[variant] = LoadedModel(
                id=row.id,
                name=row.name,
                version=row.version,
                variant=variant,
                reference_distribution=row.reference_distribution,
                estimator=estimator,
            )
        self._active = active

    @property
    def has_production(self) -> bool:
        return Variant.PRODUCTION in self._active

    @property
    def has_canary(self) -> bool:
        return Variant.CANARY in self._active

    @property
    def active_models(self) -> dict[Variant, LoadedModel]:
        return dict(self._active)

    def get(self, variant: Variant) -> LoadedModel:
        loaded = self._active.get(variant)
        if loaded is None:
            raise NoActiveModelError(f"no active {variant.value} model is loaded")
        return loaded

    def predict_batch(self, variant: Variant, feature_rows: list[list[float]]) -> list[float]:
        """Synchronous batched predict — callers run this via asyncio.to_thread."""
        loaded = self.get(variant)
        matrix = np.asarray(feature_rows, dtype=np.float64)
        return [float(v) for v in loaded.estimator.predict(matrix)]
