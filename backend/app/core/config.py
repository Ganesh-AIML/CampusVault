"""Application settings, loaded from environment variables and the repo-root `.env`.

Field names match `.env.example` (case-insensitive). Secrets are `SecretStr`, so they
print as '**********' in reprs, logs and tracebacks.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the repo root, where .env lives.
REPO_ROOT = Path(__file__).resolve().parents[3]

WEAK_JWT_SECRETS = {"", "change-me"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        # .env also holds values for docker compose (POSTGRES_USER, SEARXNG_SECRET...)
        extra="ignore",
    )

    # App
    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    jwt_secret: SecretStr = SecretStr("change-me")
    # The Docker app services set this, so a container never signs logins with the default key
    # (prod also requires a strong key; plain dev only logs a warning at startup).
    require_strong_jwt_secret: bool = False
    jwt_expire_minutes: int = Field(default=60, gt=0)
    max_upload_mb: int = Field(default=25, gt=0)
    max_upload_pages: int = Field(default=500, gt=0)
    # uploads/global/<file> and uploads/users/<user_id>/<file>; names are server-made uuids
    upload_dir: Path = REPO_ROOT / "data" / "uploads"

    # Postgres / Redis. The DB URL embeds a password, hence SecretStr.
    database_url: SecretStr = SecretStr("postgresql+asyncpg://rag:rag@127.0.0.1:5433/rag")
    redis_url: str = "redis://127.0.0.1:6379/0"

    # LLM. Cloud providers are allowed only for the synthetic sample corpus (ADR-003, I8).
    llm_provider: Literal["ollama", "openai", "google_genai", "anthropic"] = "ollama"
    llm_model: str = "qwen3:8b"  # ADR-020
    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_num_ctx: int = Field(default=8192, gt=0)
    # Layers of the LLM on the GPU; None lets Ollama decide. On the 6 GB laptop Ollama's own
    # choice plus the API's models overcommits VRAM and Windows pages GPU memory to system RAM
    # (ADR-029), so a fixed value keeps everything resident.
    llm_num_gpu: int | None = Field(default=None, ge=0)

    # Retrieval models
    embedding_model: str = "BAAI/bge-m3"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    # "auto" = cuda if available. The worker embeds on the CPU so it never holds a second copy
    # of BGE-M3 on the 6 GB GPU next to the API's copy and the LLM (ADR-021).
    ml_device: Literal["auto", "cuda", "cpu"] = "auto"
    ingest_device: Literal["auto", "cuda", "cpu"] = "cpu"
    # Query embedding (retrieval + router) in the API; None = same as ml_device. The reranker
    # always uses ml_device. CPU by default: embedding one short query there costs ~0.1 s, and
    # freeing BGE-M3's VRAM cut first-token p50 from 7.5 s to 1.7 s on the 6 GB GPU (ADR-029).
    embed_device: Literal["auto", "cuda", "cpu"] | None = "cpu"

    # Indexes: Chroma server (docker compose, host port 8001) and per-scope bm25s files
    chroma_url: str = "http://127.0.0.1:8001"
    chroma_database: str = "rag"  # tests use their own database on the same server
    bm25_dir: Path = REPO_ROOT / "data" / "bm25"
    chunk_tokens: int = Field(default=300, gt=50)
    chunk_overlap_tokens: int = Field(default=50, ge=0)
    ocr_dpi: int = Field(default=300, ge=72)

    # Web search
    searxng_url: str = "http://127.0.0.1:8080"
    web_search_enabled: bool = True

    # Evaluation only (RAGAS judge on the synthetic corpus)
    gemini_api_key: SecretStr | None = None

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, v: object) -> object:
        return None if v in ("", None) else v

    @field_validator("ollama_base_url", "searxng_url", "chroma_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @model_validator(mode="after")
    def _prod_needs_strong_jwt_secret(self) -> "Settings":
        secret = self.jwt_secret.get_secret_value()
        strict = self.app_env == "prod" or self.require_strong_jwt_secret
        if strict and (secret in WEAK_JWT_SECRETS or len(secret) < 32):
            raise ValueError(
                "JWT_SECRET must be a random string of 32+ chars "
                "(APP_ENV=prod or REQUIRE_STRONG_JWT_SECRET=true)"
            )
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
