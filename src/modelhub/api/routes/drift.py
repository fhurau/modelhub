"""GET /drift — latest drift status per feature for active models."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelhub.api.deps import get_db
from modelhub.models import DriftMetric, ModelStatus, ModelVersion
from modelhub.schemas.drift import DriftMetricOut, DriftStatusOut

router = APIRouter()


@router.get("/drift", response_model=list[DriftStatusOut])
async def drift_status(session: AsyncSession = Depends(get_db)) -> list[DriftStatusOut]:
    active = (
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
    result: list[DriftStatusOut] = []
    for model in active:
        # latest metric per feature (PostgreSQL DISTINCT ON)
        metrics = (
            (
                await session.execute(
                    select(DriftMetric)
                    .where(DriftMetric.model_id == model.id)
                    .distinct(DriftMetric.feature_name)
                    .order_by(DriftMetric.feature_name, DriftMetric.computed_at.desc())
                )
            )
            .scalars()
            .all()
        )
        result.append(
            DriftStatusOut(
                model_id=model.id,
                model_name=model.name,
                model_version=model.version,
                metrics=[DriftMetricOut.model_validate(m) for m in metrics],
            )
        )
    return result
