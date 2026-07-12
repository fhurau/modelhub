"""Model registry endpoints: list, promote, rollback."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelhub.api.deps import ServingState, get_db, get_serving_state
from modelhub.core.exceptions import InvalidTransitionError, ModelNotFoundError
from modelhub.core.logging import get_logger
from modelhub.core.security import require_api_key
from modelhub.models import ModelStatus, ModelVersion
from modelhub.schemas.model_admin import ModelVersionOut

router = APIRouter()
log = get_logger(__name__)


@router.get("/models", response_model=list[ModelVersionOut])
async def list_models(session: AsyncSession = Depends(get_db)) -> list[ModelVersion]:
    rows = await session.execute(select(ModelVersion).order_by(ModelVersion.trained_at.desc()))
    return list(rows.scalars().all())


async def _get_model(session: AsyncSession, model_id: uuid.UUID) -> ModelVersion:
    row = await session.get(ModelVersion, model_id)
    if row is None:
        raise ModelNotFoundError(f"no model with id {model_id}")
    return row


async def _single_active(
    session: AsyncSession, name: str, status: ModelStatus
) -> ModelVersion | None:
    rows = await session.execute(
        select(ModelVersion).where(ModelVersion.name == name, ModelVersion.status == status)
    )
    return rows.scalars().first()


@router.post(
    "/admin/models/{model_id}/promote",
    response_model=ModelVersionOut,
    dependencies=[Depends(require_api_key)],
)
async def promote_model(
    model_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    state: ServingState = Depends(get_serving_state),
) -> ModelVersion:
    """staging -> canary, or canary -> production (previous production is archived)."""
    async with session.begin():
        row = await _get_model(session, model_id)
        if row.status == ModelStatus.STAGING:
            existing_canary = await _single_active(session, row.name, ModelStatus.CANARY)
            if existing_canary is not None:
                raise InvalidTransitionError(
                    f"a canary is already active ({existing_canary.version}); "
                    "promote or roll it back first"
                )
            row.status = ModelStatus.CANARY
        elif row.status == ModelStatus.CANARY:
            current_production = await _single_active(session, row.name, ModelStatus.PRODUCTION)
            if current_production is not None:
                current_production.status = ModelStatus.ARCHIVED
            row.status = ModelStatus.PRODUCTION
            row.promoted_at = datetime.now(UTC)
        else:
            raise InvalidTransitionError(f"cannot promote a model in status '{row.status.value}'")
        log.info("model promoted", model=row.name, version=row.version, status=row.status.value)
    await state.loader.refresh(session)
    return row


@router.post(
    "/admin/models/{model_id}/rollback",
    response_model=ModelVersionOut,
    dependencies=[Depends(require_api_key)],
)
async def rollback_model(
    model_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    state: ServingState = Depends(get_serving_state),
) -> ModelVersion:
    """Archive the current production model and restore the previous production version."""
    async with session.begin():
        row = await _get_model(session, model_id)
        if row.status != ModelStatus.PRODUCTION:
            raise InvalidTransitionError("only the current production model can be rolled back")
        previous = (
            (
                await session.execute(
                    select(ModelVersion)
                    .where(
                        ModelVersion.name == row.name,
                        ModelVersion.status == ModelStatus.ARCHIVED,
                        ModelVersion.promoted_at.is_not(None),
                        ModelVersion.id != row.id,
                    )
                    .order_by(ModelVersion.promoted_at.desc())
                )
            )
            .scalars()
            .first()
        )
        if previous is None:
            raise InvalidTransitionError("no previously promoted version available to roll back to")
        row.status = ModelStatus.ARCHIVED
        previous.status = ModelStatus.PRODUCTION
        previous.promoted_at = datetime.now(UTC)
        log.warning(
            "model rolled back",
            model=row.name,
            from_version=row.version,
            to_version=previous.version,
        )
    await state.loader.refresh(session)
    return previous
