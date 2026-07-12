"""POST /predict — micro-batched, canary-routed inference."""

import time
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends

from modelhub.api.deps import ServingState, get_serving_state
from modelhub.core import metrics
from modelhub.core.logging import get_logger
from modelhub.db.session import get_session_factory
from modelhub.features import RECIPE_FEATURES, USER_FEATURES, assemble_feature_vector
from modelhub.models import Prediction, Variant
from modelhub.schemas.predict import PredictRequest, PredictResponse

router = APIRouter()
log = get_logger(__name__)


async def _resolve_features(state: ServingState, request: PredictRequest) -> dict[str, float]:
    if request.user_features is not None:
        user = request.user_features
    else:
        assert request.user_id is not None  # enforced by schema validator
        user = await state.feature_store.get_features("user", request.user_id)
    if request.recipe_features is not None:
        recipe = request.recipe_features
    else:
        assert request.recipe_id is not None
        recipe = await state.feature_store.get_features("recipe", request.recipe_id)
    merged = {name: user[name] for name in USER_FEATURES if name in user}
    merged.update({name: recipe[name] for name in RECIPE_FEATURES if name in recipe})
    return merged


async def _log_prediction(
    model_id: uuid.UUID,
    request_id: uuid.UUID,
    features: dict[str, float],
    score: float,
    latency_ms: float,
    batch_size: int,
    variant: Variant,
) -> None:
    """Async write-behind to the prediction log; must never break the request path."""
    try:
        async with get_session_factory()() as session, session.begin():
            session.add(
                Prediction(
                    model_id=model_id,
                    request_id=request_id,
                    input_features=features,
                    prediction={"score": score},
                    latency_ms=latency_ms,
                    batch_size=batch_size,
                    variant=variant,
                )
            )
    except Exception:
        log.exception("failed to write prediction log", request_id=str(request_id))


@router.post("/predict", response_model=PredictResponse)
async def predict(
    request: PredictRequest,
    background: BackgroundTasks,
    state: ServingState = Depends(get_serving_state),
) -> PredictResponse:
    started = time.perf_counter()
    request_id = uuid.uuid4()

    features = await _resolve_features(state, request)
    vector = assemble_feature_vector(features)

    variant = state.router.choose(canary_available=state.loader.has_canary)
    loaded = state.loader.get(variant)
    result = await state.batchers[variant].submit(vector)
    latency_ms = (time.perf_counter() - started) * 1000.0

    metrics.BATCH_SIZE.observe(result.batch_size)
    metrics.PREDICTIONS_TOTAL.labels(model_version=loaded.version, variant=variant.value).inc()
    background.add_task(
        _log_prediction,
        model_id=loaded.id,
        request_id=request_id,
        features=features,
        score=result.value,
        latency_ms=latency_ms,
        batch_size=result.batch_size,
        variant=variant,
    )
    return PredictResponse(
        request_id=request_id,
        score=result.value,
        model_name=loaded.name,
        model_version=loaded.version,
        variant=variant,
        batch_size=result.batch_size,
        latency_ms=latency_ms,
    )
