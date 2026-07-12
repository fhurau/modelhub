"""Redis-backed feature store for precomputed user/recipe feature vectors."""

import json

import redis.asyncio as aioredis

from modelhub.core.exceptions import FeaturesNotFoundError

_KEY_TEMPLATE = "features:{entity_type}:{entity_id}"


class FeatureStore:
    def __init__(self, redis_url: str) -> None:
        self._redis: aioredis.Redis = aioredis.from_url(redis_url, decode_responses=True)

    async def set_features(
        self, entity_type: str, entity_id: str, features: dict[str, float]
    ) -> None:
        key = _KEY_TEMPLATE.format(entity_type=entity_type, entity_id=entity_id)
        await self._redis.set(key, json.dumps(features))

    async def get_features(self, entity_type: str, entity_id: str) -> dict[str, float]:
        key = _KEY_TEMPLATE.format(entity_type=entity_type, entity_id=entity_id)
        raw = await self._redis.get(key)
        if raw is None:
            raise FeaturesNotFoundError(f"no precomputed features for {entity_type} '{entity_id}'")
        loaded: dict[str, float] = json.loads(raw)
        return loaded

    async def ping(self) -> bool:
        return bool(await self._redis.ping())

    async def close(self) -> None:
        await self._redis.aclose()
