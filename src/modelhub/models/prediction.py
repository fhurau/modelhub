"""Prediction log table — audit trail and drift-detection data source."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Enum, ForeignKey, Integer, Numeric, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.sqltypes import DateTime

from modelhub.db.base import Base
from modelhub.models.model_version import JsonB


class Variant(enum.StrEnum):
    PRODUCTION = "production"
    CANARY = "canary"


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("models.id"), index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    input_features: Mapped[dict[str, Any]] = mapped_column(JsonB)
    prediction: Mapped[dict[str, Any]] = mapped_column(JsonB)
    latency_ms: Mapped[float] = mapped_column(Numeric(asdecimal=False))
    batch_size: Mapped[int] = mapped_column(Integer)
    variant: Mapped[Variant] = mapped_column(
        Enum(Variant, values_callable=lambda e: [m.value for m in e], name="prediction_variant")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )
