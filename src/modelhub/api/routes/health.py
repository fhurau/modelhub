"""GET /health — DB & Redis connectivity plus at-least-one-production-model check."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modelhub.api.deps import ServingState, get_db, get_serving_state
from modelhub.core.logging import get_logger

router = APIRouter()
log = get_logger(__name__)


@router.get("/health")
async def health(
    response: Response,
    session: AsyncSession = Depends(get_db),
    state: ServingState = Depends(get_serving_state),
) -> dict[str, object]:
    checks = {"database": False, "redis": False, "production_model_loaded": False}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        log.exception("health: database check failed")
    try:
        checks["redis"] = await state.feature_store.ping()
    except Exception:
        log.exception("health: redis check failed")
    checks["production_model_loaded"] = state.loader.has_production

    healthy = all(checks.values())
    response.status_code = 200 if healthy else 503
    return {"status": "ok" if healthy else "degraded", "checks": checks}
