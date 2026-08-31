from redis.asyncio import Redis, from_url

from app.core.config import settings

_redis: Redis | None = None


def get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = from_url(settings.redis_url, decode_responses=True, max_connections=settings.redis_max_connections)
    return _redis


class RateLimitExceeded(Exception):
    pass


async def enforce_rate_limit(*, key: str, limit: int, window_seconds: int) -> None:
    """Fixed-window counter backed by Redis. Raises RateLimitExceeded when the
    caller has exceeded `limit` requests within `window_seconds`."""
    redis = get_redis()
    current = await redis.incr(key)
    if current == 1:
        await redis.expire(key, window_seconds)
    if current > limit:
        raise RateLimitExceeded(f"Rate limit exceeded for {key}")
