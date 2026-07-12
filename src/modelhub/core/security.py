"""API-key protection for admin endpoints (promote/rollback)."""

import secrets

from fastapi import Security
from fastapi.security import APIKeyHeader

from modelhub.config import get_settings
from modelhub.core.exceptions import UnauthorizedError

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(api_key: str | None = Security(api_key_header)) -> None:
    expected = get_settings().admin_api_key
    if api_key is None or not secrets.compare_digest(api_key, expected):
        raise UnauthorizedError("valid X-API-Key header required")
