"""Schemas for /drift."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from modelhub.monitoring.psi import PSI_MODERATE_THRESHOLD


class DriftMetricOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    model_id: uuid.UUID
    feature_name: str
    psi_score: float
    is_drifted: bool
    computed_at: datetime

    @property
    def level(self) -> str:  # pragma: no cover - convenience only
        if self.is_drifted:
            return "drifted"
        return "moderate" if self.psi_score >= PSI_MODERATE_THRESHOLD else "ok"


class DriftStatusOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_id: uuid.UUID
    model_name: str
    model_version: str
    metrics: list[DriftMetricOut]
