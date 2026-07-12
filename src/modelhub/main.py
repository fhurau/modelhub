"""FastAPI entrypoint: app assembly, lifespan wiring, error format, metrics."""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager

import sentry_sdk
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.exceptions import HTTPException as StarletteHTTPException

from modelhub.api.deps import ServingState
from modelhub.api.routes import drift, health, models_admin, predict
from modelhub.config import get_settings
from modelhub.core.exceptions import ModelHubError
from modelhub.core.logging import configure_logging, get_logger
from modelhub.db.session import dispose_engine, get_session_factory
from modelhub.models import Variant
from modelhub.monitoring.drift_job import create_drift_scheduler
from modelhub.serving.canary_router import CanaryRouter
from modelhub.serving.feature_store import FeatureStore
from modelhub.serving.micro_batcher import MicroBatcher
from modelhub.serving.model_loader import ModelLoader

log = get_logger(__name__)


def _make_predict_fn(
    loader: ModelLoader, variant: Variant
) -> Callable[[list[list[float]]], Awaitable[Sequence[float]]]:
    async def predict_fn(batch: list[list[float]]) -> Sequence[float]:
        return await asyncio.to_thread(loader.predict_batch, variant, batch)

    return predict_fn


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.sentry_dsn:
        sentry_sdk.init(dsn=settings.sentry_dsn, traces_sample_rate=0.1)

    loader = ModelLoader()
    async with get_session_factory()() as session:
        await loader.refresh(session)
    log.info(
        "models loaded",
        active={v.value: m.version for v, m in loader.active_models.items()},
    )

    batchers = {
        variant: MicroBatcher(
            _make_predict_fn(loader, variant),
            max_batch_size=settings.max_batch_size,
            max_wait_ms=settings.max_wait_ms,
        )
        for variant in Variant
    }
    for batcher in batchers.values():
        batcher.start()

    scheduler = create_drift_scheduler(settings)
    scheduler.start()

    app.state.serving = ServingState(
        loader=loader,
        router=CanaryRouter(settings.canary_traffic_percent),
        feature_store=FeatureStore(settings.redis_url),
        batchers=batchers,
    )
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        for batcher in batchers.values():
            await batcher.stop()
        await app.state.serving.feature_store.close()
        await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title="ModelHub",
        description="Production-grade ML model serving: versioning, micro-batching, "
        "canary rollout, drift detection.",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.include_router(predict.router, tags=["inference"])
    app.include_router(models_admin.router, tags=["registry"])
    app.include_router(drift.router, tags=["monitoring"])
    app.include_router(health.router, tags=["ops"])

    Instrumentator().instrument(app).expose(app, endpoint="/metrics", tags=["ops"])

    @app.middleware("http")
    async def request_logging(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in ("/metrics", "/health"):  # keep scrape/probe noise out
            return await call_next(request)
        started = time.perf_counter()
        response = await call_next(request)
        log.info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        return response

    @app.exception_handler(ModelHubError)
    async def modelhub_error_handler(request: Request, exc: ModelHubError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "error_code": exc.error_code},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "error_code": "http_error"},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": str(exc.errors()), "error_code": "validation_error"},
        )

    return app


app = create_app()
