"""Application settings, read from environment variables (prefix MODELHUB_)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MODELHUB_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://modelhub:modelhub@localhost:5432/modelhub"
    redis_url: str = "redis://localhost:6379/0"
    artifact_dir: Path = Path("./artifacts")

    # Micro-batcher
    max_batch_size: int = 32
    max_wait_ms: int = 10

    # Canary routing
    canary_traffic_percent: float = 10.0

    # Drift detection
    drift_interval_minutes: int = 15
    drift_psi_threshold: float = 0.25
    drift_min_samples: int = 100
    drift_lookback_hours: int = 24

    # Auth
    admin_api_key: str = "change-me-admin-key"

    # Observability
    sentry_dsn: str = ""
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
