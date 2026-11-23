import asyncio

import pytest

from app.api import health


async def ok_check(*_):
    return True, {}


async def failing_check(*_):
    raise ConnectionError("could not connect to postgresql://rag:pw123@localhost")


def patch_checks(monkeypatch, **overrides):
    for name in ("check_database", "check_redis", "check_ollama", "check_searxng", "check_chroma"):
        monkeypatch.setattr(health, name, overrides.get(name, ok_check))


def test_all_ok_returns_200(client, monkeypatch):
    patch_checks(monkeypatch)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert set(body["checks"]) == {"database", "redis", "ollama", "searxng", "chroma"}


def test_one_failure_returns_503_with_error_type_only(client, monkeypatch):
    patch_checks(monkeypatch, check_database=failing_check)
    resp = client.get("/api/health")
    assert resp.status_code == 503
    db = resp.json()["checks"]["database"]
    assert db == {"ok": False, "latency_ms": db["latency_ms"], "error_type": "ConnectionError"}
    assert "pw123" not in resp.text  # connection strings never leak through health


@pytest.mark.asyncio
async def test_slow_check_times_out():
    async def slow():
        await asyncio.sleep(5)
        return True, {}

    result = await health.timed(slow, timeout_s=0.05)
    assert result["ok"] is False
    assert result["error_type"] == "TimeoutError"


@pytest.mark.integration
def test_real_services(client):
    """Needs `docker compose up -d` and Ollama running."""
    checks = client.get("/api/health").json()["checks"]
    assert checks["database"]["ok"], checks["database"]
    assert checks["redis"]["ok"], checks["redis"]
    assert checks["searxng"]["ok"], checks["searxng"]
    assert checks["chroma"]["ok"], checks["chroma"]
    assert "version" in checks["ollama"], checks["ollama"]  # reachable (model may not be pulled)
