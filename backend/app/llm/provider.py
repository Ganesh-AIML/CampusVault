"""Chat model behind one switch (ADR-003). Default: local Ollama (qwen3:8b, thinking off, ADR-020).
Cloud providers are allowed only for the synthetic sample corpus (SECURITY.md I8)."""

from __future__ import annotations

from typing import Any

from app.core.config import Settings


def get_chat_model(settings: Settings, temperature: float = 0.1) -> Any:
    from langchain.chat_models import init_chat_model

    if settings.llm_provider == "ollama":
        return init_chat_model(
            settings.llm_model,
            model_provider="ollama",
            base_url=settings.ollama_base_url,
            num_ctx=settings.llm_num_ctx,
            reasoning=False,  # qwen3: no <think> block; faster, and nothing hidden to leak
            temperature=temperature,
            keep_alive="30m",
            **({"num_gpu": settings.llm_num_gpu} if settings.llm_num_gpu is not None else {}),
        )
    return init_chat_model(
        settings.llm_model, model_provider=settings.llm_provider, temperature=temperature
    )
