"""GET /api/health: reachability of Postgres, Redis, Ollama and SearXNG.

Checks run in parallel, each with a timeout. Failures report the exception *type* only:
messages can contain connection strings with passwords. Returns 503 if any check fails.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2
from fastapi import APIRouter, Request, Response
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

router = APIRouter(tags=["health"])

CHECK_TIMEOUT_S = 2.0

CheckResult = tuple[bool, dict[str, Any]]


async def check_database(engine: AsyncEngine) -> CheckResult:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return True, {}


async def check_redis(redis: Redis) -> CheckResult:
    return bool(await redis.ping()), {}


async def check_ollama(http: httpx2.AsyncClient, base_url: str, model: str) -> CheckResult:
    """Healthy only if Ollama answers AND the configured model is pulled."""
    version = (await http.get(f"{base_url}/api/version")).raise_for_status().json()["version"]
    tags = (await http.get(f"{base_url}/api/tags")).raise_for_status().json()
    names = {m["name"] for m in tags.get("models", [])}
    available = model in names or f"{model}:latest" in names
    return available, {"version": version, "model": model, "model_available": available}


async def check_searxng(http: httpx2.AsyncClient, base_url: str) -> CheckResult:
    # /healthz does not run a search, so health checks never send anything to the web.
    (await http.get(f"{base_url}/healthz")).raise_for_status()
    return True, {}


async def check_chroma(http: httpx2.AsyncClient, base_url: str) -> CheckResult:
    (await http.get(f"{base_url}/api/v2/heartbeat")).raise_for_status()
    return True, {}


async def timed(
    check: Callable[[], Awaitable[CheckResult]], timeout_s: float = CHECK_TIMEOUT_S
) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        async with asyncio.timeout(timeout_s):
            ok, detail = await check()
    except Exception as exc:  # any failure = unhealthy; report the type only
        ok, detail = False, {"error_type": type(exc).__name__}
    latency_ms = round((time.perf_counter() - start) * 1000)
    return {"ok": ok, "latency_ms": latency_ms, **detail}


@router.get("/health")
async def health(request: Request, response: Response) -> dict[str, Any]:
    state = request.app.state
    s = state.settings
    names = ("database", "redis", "ollama", "searxng", "chroma")
    results = await asyncio.gather(
        timed(lambda: check_database(state.engine)),
        timed(lambda: check_redis(state.redis)),
        timed(lambda: check_ollama(state.http, s.ollama_base_url, s.llm_model)),
        timed(lambda: check_searxng(state.http, s.searxng_url)),
        timed(lambda: check_chroma(state.http, s.chroma_url)),
    )
    checks = dict(zip(names, results, strict=True))
    all_ok = all(c["ok"] for c in checks.values())
    response.status_code = 200 if all_ok else 503
    return {"status": "ok" if all_ok else "degraded", "checks": checks}
