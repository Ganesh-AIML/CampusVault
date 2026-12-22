import pytest
from pydantic import ValidationError

from app.core.config import Settings


def make(**overrides) -> Settings:
    # _env_file=None: tests never depend on (or read) the developer's .env
    return Settings(_env_file=None, **overrides)


def test_defaults_match_env_example():
    s = make()
    assert s.app_env == "dev"
    assert s.llm_provider == "ollama"
    assert s.database_url.get_secret_value().endswith("@127.0.0.1:5433/rag")
    assert s.max_upload_bytes == 25 * 1024 * 1024
    assert s.gemini_api_key is None


def test_env_vars_override(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "qwen3:8b")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "false")
    monkeypatch.setenv("SEARXNG_URL", "http://localhost:8080/")
    s = make()
    assert s.llm_model == "qwen3:8b"
    assert s.web_search_enabled is False
    assert s.searxng_url == "http://localhost:8080"


def test_empty_gemini_key_is_none(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert make().gemini_api_key is None


def test_secrets_are_masked_in_repr():
    s = make(jwt_secret="super-secret-value-123", database_url="postgresql://u:pw123@h/db")
    text = repr(s) + str(s.model_dump())
    assert "super-secret-value-123" not in text
    assert "pw123" not in text


def test_prod_rejects_weak_jwt_secret():
    with pytest.raises(ValidationError):
        make(app_env="prod")
    with pytest.raises(ValidationError):
        make(app_env="prod", jwt_secret="short")
    assert make(app_env="prod", jwt_secret="x" * 32).app_env == "prod"


def test_containers_reject_weak_jwt_secret_even_in_dev():
    assert make(app_env="dev").app_env == "dev"  # native dev: allowed, warned at startup
    with pytest.raises(ValidationError):
        make(app_env="dev", require_strong_jwt_secret=True)
    assert make(require_strong_jwt_secret=True, jwt_secret="x" * 32).require_strong_jwt_secret
