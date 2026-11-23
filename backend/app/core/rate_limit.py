"""Fixed-window counters in Redis (used to slow down login brute force)."""

from __future__ import annotations

import hashlib

from redis.asyncio import Redis


def _key(name: str, ident: str) -> str:
    # hash the identifier so emails and IPs are not stored in Redis in clear text
    return f"rl:{name}:{hashlib.sha256(ident.lower().encode()).hexdigest()[:32]}"


async def is_limited(redis: Redis, name: str, ident: str, limit: int) -> bool:
    count = await redis.get(_key(name, ident))
    return count is not None and int(count) >= limit


async def hit(redis: Redis, name: str, ident: str, window_s: int) -> int:
    key = _key(name, ident)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, window_s, nx=True)
        count, _ = await pipe.execute()
    return int(count)


async def reset(redis: Redis, name: str, ident: str) -> None:
    await redis.delete(_key(name, ident))
