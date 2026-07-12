"""Model registry table."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Enum, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.sqltypes import JSON, DateTime, Text

from modelhub.db.base import Base

# JSONB on PostgreSQL, plain JSON elsewhere (keeps unit tests DB-agnostic)
JsonB = JSON().with_variant(JSONB(), "postgresql")


class ModelStatus(enum.StrEnum):
    STAGING = "staging"
    CANARY = "canary"
    PRODUCTION = "production"
    ARCHIVED = "archived"


class ModelVersion(Base):
    __tablename__ = "models"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    status: Mapped[ModelStatus] = mapped_column(
        Enum(ModelStatus, values_callable=lambda e: [m.value for m in e], name="model_status"),
        index=True,
    )
    artifact_uri: Mapped[str] = mapped_column(Text)
    metrics: Mapped[dict[str, Any]] = mapped_column(JsonB)
    reference_distribution: Mapped[dict[str, Any]] = mapped_column(JsonB)
    trained_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
