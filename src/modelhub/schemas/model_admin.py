"""Schemas for the model registry endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from modelhub.models import ModelStatus


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: uuid.UUID
    name: str
    version: str
    status: ModelStatus
    artifact_uri: str
    metrics: dict[str, Any]
    trained_at: datetime
    promoted_at: datetime | None
