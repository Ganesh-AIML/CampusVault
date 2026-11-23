"""Answer cache in Redis.

Key = hash of (user id, normalised standalone question, KB versions of every scope the user can
read, model, prompt version). Scoping by user means one faculty member's cached answer (which
may quote their private documents) is never served to another. Any upload or delete bumps a KB
version, so every key built from the old version stops matching: invalidation without scanning.
Only grounded KB answers are cached (not refusals, summaries or, later, web answers).
The key is a hash, so questions are not readable from Redis keys.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from typing import Any

from redis.asyncio import Redis

TTL_S = 7 * 24 * 3600
_PUNCT_END = re.compile(r"[\s?.!]+$")


def normalise(question: str) -> str:
    return _PUNCT_END.sub("", " ".join(question.lower().split()))


def cache_key(
    user_id: uuid.UUID, question: str, kb_versions: dict[str, int], model: str, prompt: str
) -> str:
    payload = json.dumps(
        [str(user_id), normalise(question), sorted(kb_versions.items()), model, prompt]
    )
    return "ans:" + hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class CachedAnswer:
    answer: str
    sources: list[dict[str, Any]]


async def get(redis: Redis, key: str) -> CachedAnswer | None:
    raw = await redis.get(key)
    if raw is None:
        return None
    data = json.loads(raw)
    return CachedAnswer(data["answer"], data["sources"])


async def put(redis: Redis, key: str, answer: CachedAnswer, ttl_s: int = TTL_S) -> None:
    await redis.set(key, json.dumps({"answer": answer.answer, "sources": answer.sources}), ex=ttl_s)
