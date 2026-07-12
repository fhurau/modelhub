"""Request/response schemas for /predict."""

import uuid

from pydantic import BaseModel, Field, model_validator

from modelhub.models import Variant


class PredictRequest(BaseModel):
    """Features come either precomputed from the feature store (by entity id)
    or inline; inline wins when both are given."""

    user_id: str | None = None
    recipe_id: str | None = None
    user_features: dict[str, float] | None = None
    recipe_features: dict[str, float] | None = None

    @model_validator(mode="after")
    def _require_id_or_features(self) -> "PredictRequest":
        if self.user_id is None and self.user_features is None:
            raise ValueError("either user_id or user_features is required")
        if self.recipe_id is None and self.recipe_features is None:
            raise ValueError("either recipe_id or recipe_features is required")
        return self


class PredictResponse(BaseModel):
    request_id: uuid.UUID
    score: float = Field(description="predicted relevance/engagement score in [0, 1]")
    model_name: str
    model_version: str
    variant: Variant
    batch_size: int
    latency_ms: float
