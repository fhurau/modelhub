"""Per-feature drift metric table, written by the scheduled drift job."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Numeric, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.sqltypes import DateTime

from modelhub.db.base import Base


class DriftMetric(Base):
    __tablename__ = "drift_metrics"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("models.id"), index=True)
    feature_name: Mapped[str] = mapped_column(Text)
    psi_score: Mapped[float] = mapped_column(Numeric(asdecimal=False))
    is_drifted: Mapped[bool] = mapped_column(Boolean)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )
