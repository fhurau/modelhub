# --- build stage: build the wheel ---
FROM python:3.14-slim AS builder
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir build && python -m build --wheel


# --- runtime stage ---
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN useradd --create-home --uid 1000 modelhub
WORKDIR /app

COPY --from=builder /build/dist/*.whl /tmp/
RUN pip install /tmp/*.whl && rm -f /tmp/*.whl

# migrations, training scripts, and demo tooling ship with the image so the
# whole lifecycle can be exercised with `docker compose exec/run`
COPY alembic.ini ./
COPY alembic ./alembic
COPY training ./training
COPY scripts ./scripts

RUN mkdir -p /artifacts && chown modelhub:modelhub /artifacts
USER modelhub
EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn modelhub.main:app --host 0.0.0.0 --port 8000"]
