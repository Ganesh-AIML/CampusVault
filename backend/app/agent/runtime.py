"""Builds the chat graph with its dependencies once per process, on the first chat request
(loading BGE-M3, the reranker and the LLM connection takes tens of seconds; health checks and
document routes should not wait for that). Tests pass fakes through `overrides`.

The LangGraph checkpointer stores each thread's message history in Postgres (its own tables,
created by `setup()`), through psycopg. On Windows psycopg needs the selector event loop:
run uvicorn with `--loop asyncio:SelectorEventLoop` (see CLAUDE.md).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from app.agent.graph import ChatDeps, build_graph
from app.agent.router import EmbeddingRouter
from app.agent.web import searxng_search
from app.core.config import Settings
from app.ml import registry
from app.retrieval.gate import Gate
from app.retrieval.retriever import Bm25Cache, Retriever
from app.retrieval.stores.chroma_store import ChromaStore


def psycopg_url(settings: Settings) -> str:
    return settings.database_url.get_secret_value().replace(
        "postgresql+asyncpg://", "postgresql://"
    )


@dataclass
class ChatRuntime:
    deps: ChatDeps
    graph: Any
    checkpointer: Any
    store: Any
    pool: Any

    @classmethod
    async def create(
        cls,
        settings: Settings,
        redis: Any,
        sessionmaker: Any,
        http: Any,
        overrides: dict[str, Any],
    ) -> ChatRuntime:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from langgraph.store.postgres.aio import AsyncPostgresStore
        from psycopg.rows import dict_row
        from psycopg_pool import AsyncConnectionPool

        device = registry.resolve_device(settings.ml_device)
        embed_device = registry.resolve_device(settings.embed_device or settings.ml_device)
        embed_query = overrides.get("embed_query") or (
            lambda q: registry.embed([q], settings.embedding_model, embed_device)[0]
        )
        rerank = overrides.get("rerank") or (
            lambda q, texts: registry.rerank_scores(q, texts, settings.reranker_model, device)
        )
        if "llm" in overrides:
            llm = overrides["llm"]
        else:
            from app.llm.provider import get_chat_model

            llm = get_chat_model(settings)
        retriever = Retriever(
            ChromaStore(settings.chroma_url, settings.chroma_database),
            Bm25Cache(settings.bm25_dir),
            embed_query,
            rerank,
        )
        if "embed_query" in overrides:
            one = overrides["embed_query"]

            def embed_texts(texts: list[str]) -> Any:
                return [one(t) for t in texts]
        else:

            def embed_texts(texts: list[str]) -> Any:
                return registry.embed(texts, settings.embedding_model, embed_device)

        web = overrides.get("web_search") or (
            lambda q: searxng_search(http, settings.searxng_url, q)
        )

        pool = AsyncConnectionPool(
            psycopg_url(settings),
            open=False,
            min_size=1,
            max_size=5,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await pool.open()
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()  # idempotent: creates/upgrades LangGraph's own tables
        store = AsyncPostgresStore(pool)  # long-term user preferences
        await store.setup()
        deps = ChatDeps(
            settings,
            llm,
            retriever,
            overrides.get("gate") or Gate.load(),
            redis,
            sessionmaker,
            EmbeddingRouter(embed_texts),
            store,
            web,
        )
        return cls(deps, build_graph(deps, checkpointer), checkpointer, store, pool)

    async def close(self) -> None:
        await self.pool.close()


_lock = asyncio.Lock()


async def get_runtime(app: Any) -> ChatRuntime:
    state = app.state
    if getattr(state, "chat", None) is None:
        async with _lock:
            if getattr(state, "chat", None) is None:
                state.chat = await ChatRuntime.create(
                    state.settings,
                    state.redis,
                    state.sessionmaker,
                    state.http,
                    getattr(state, "chat_overrides", {}) or {},
                )
    return state.chat
