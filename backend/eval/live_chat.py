"""Run golden questions through the live chat graph in-process, with per-stage timings.

Same graph, models (qwen3 via Ollama, BGE-M3, reranker on the configured device), Chroma, BM25
and Postgres as the API, called the way `app.api.chat.run_turn` calls it, minus HTTP and the
message/query-log writes. Kept apart from the dev data:
  - answer cache in Redis database 14 (flushed on start and exit), not the API's database 0;
  - preferences in an empty in-memory store, so saved "remember ..." notes do not change answers;
  - web search replaced by a stub returning nothing: no query ever leaves the machine. If the
    graph pauses for web permission, the turn is recorded as `permission_requested`;
  - a fresh thread per question; its checkpoints are deleted afterwards.

Used by eval/run_latency.py and eval/run_ragas.py.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

EVAL_REDIS_DB = 14


@dataclass
class TurnResult:
    question: str
    standalone: str = ""
    route: str = ""
    answer: str = ""
    contexts: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    cache_hit: bool = False
    gate: dict[str, Any] = field(default_factory=dict)
    permission_requested: bool = False
    retrieval_ms: float | None = None
    first_token_ms: float | None = None
    total_ms: float = 0.0
    llm_calls: list[dict[str, Any]] = field(default_factory=list)  # Ollama's own counters

    @property
    def answered_from_kb(self) -> bool:
        return self.route in ("question", "cache") and bool(self.sources)


OLLAMA_STATS = (
    "prompt_eval_count",
    "prompt_eval_duration",
    "eval_count",
    "eval_duration",
    "load_duration",
)


def llm_stats_handler(sink: list[dict[str, Any]]) -> Any:
    """LangChain callback that records Ollama's per-call stats (token counts, durations in
    ns) for every LLM call in the turn."""
    from langchain_core.callbacks import AsyncCallbackHandler

    class Handler(AsyncCallbackHandler):
        async def on_llm_end(self, response: Any, **_: Any) -> None:
            for gens in response.generations:
                for g in gens:
                    meta = dict(g.generation_info or {})
                    msg = getattr(g, "message", None)
                    meta.update(getattr(msg, "response_metadata", None) or {})
                    if "prompt_eval_count" in meta:
                        sink.append({k: meta.get(k) for k in OLLAMA_STATS})

    return Handler()


class LiveChat:
    def __init__(self, top_n: int | None = None) -> None:
        """`top_n`: passages given to the LLM (default: RetrievalConfig's 5), for tuning."""
        self.runtime: Any = None
        self.users: dict[str, Any] = {}
        self.top_n = top_n
        self._retrieval_ms: list[float] = []

    async def __aenter__(self) -> LiveChat:
        from langgraph.store.memory import InMemoryStore
        from redis.asyncio import Redis
        from sqlalchemy import select

        from app.agent.runtime import ChatRuntime
        from app.api.deps import AuthUser
        from app.core.config import get_settings
        from app.db.models import User
        from app.db.session import create_engine, create_sessionmaker
        from scripts.seed_users import SEED_USERS

        settings = get_settings()
        self.settings = settings
        self.engine = create_engine(settings)
        sessions = create_sessionmaker(self.engine)
        self.redis = Redis.from_url(settings.redis_url, db=EVAL_REDIS_DB)
        await self.redis.flushdb()

        async def no_web(_query: str) -> list[Any]:
            return []

        self.runtime = await ChatRuntime.create(
            settings, self.redis, sessions, None, {"web_search": no_web}
        )
        self.runtime.deps.store = InMemoryStore()

        retriever = self.runtime.deps.retriever
        inner = retriever.retrieve

        async def timed_retrieve(
            db: Any, user: Any, query: str, cfg: Any = None, project_id: Any = None
        ) -> Any:
            from dataclasses import replace

            from app.retrieval.retriever import RetrievalConfig

            cfg = cfg or RetrievalConfig()
            if self.top_n is not None:
                cfg = replace(cfg, top_n=self.top_n)
            t = time.perf_counter()
            try:
                return await inner(db, user, query, cfg, project_id)
            finally:
                self._retrieval_ms.append((time.perf_counter() - t) * 1000)

        retriever.retrieve = timed_retrieve  # instance attribute shadows the method

        async with sessions() as db:
            for su in SEED_USERS:
                u = await db.scalar(select(User).where(User.email == su.email))
                if u is None:
                    raise SystemExit("Seed users missing: run scripts.ingest_sample first")
                self.users[su.corpus_owner or "admin"] = AuthUser(u.id, u.email, u.name, u.role)
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self.runtime is not None:
            await self.runtime.close()
        await self.redis.flushdb()
        await self.redis.aclose()
        await self.engine.dispose()

    async def ask(
        self,
        user: str,
        question: str,
        history: list[dict[str, str]] | None = None,
        thread_id: uuid.UUID | None = None,
        keep_thread: bool = False,
    ) -> TurnResult:
        """One turn. `history` (golden follow-ups) is sent as earlier messages of the thread."""
        from langchain_core.messages import AIMessage, HumanMessage

        from app.agent.graph import new_turn
        from app.api.chat import graph_config, pending_interrupt

        thread_id = thread_id or uuid.uuid4()
        # graph_config takes a thread row; eval threads have no row and no project
        thread = SimpleNamespace(id=thread_id, project_id=None)
        config = graph_config(thread, self.users[user])  # type: ignore[arg-type]
        result = TurnResult(question)
        config["callbacks"] = [llm_stats_handler(result.llm_calls)]
        graph_input = new_turn(question)
        if history:
            prior = [
                HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"])
                for m in history
            ]
            graph_input["messages"] = [*prior, *graph_input["messages"]]

        self._retrieval_ms.clear()
        final: dict[str, Any] = {}
        started = time.perf_counter()
        try:
            async for mode, chunk in self.runtime.graph.astream(
                graph_input, config, stream_mode=["custom", "values"]
            ):
                if mode == "values":
                    final = chunk
                elif chunk.get("type") == "token" and result.first_token_ms is None:
                    result.first_token_ms = (time.perf_counter() - started) * 1000
            result.permission_requested = await pending_interrupt(self.runtime, config) is not None
            result.total_ms = (time.perf_counter() - started) * 1000
        finally:
            if not keep_thread:
                await self.runtime.checkpointer.adelete_thread(str(thread_id))

        result.standalone = final.get("standalone", "")
        result.route = final.get("route") or "question"
        result.answer = final.get("answer", "")
        result.contexts = [p["context"] for p in final.get("passages", [])]
        result.sources = final.get("sources", [])
        result.cache_hit = bool(final.get("cache_hit"))
        result.gate = final.get("gate") or {}
        if self._retrieval_ms:
            result.retrieval_ms = self._retrieval_ms[0]
        return result


def run(coro: Any) -> Any:
    """asyncio.run with the selector loop: psycopg (LangGraph's checkpointer) cannot use the
    Windows default proactor loop, the same reason uvicorn runs with --loop SelectorEventLoop."""
    import asyncio

    return asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)


def percentiles(values: list[float]) -> dict[str, float | int | None]:
    """p50 / p95 (nearest-rank on the sorted sample) and n."""
    import statistics

    if not values:
        return {"n": 0, "p50": None, "p95": None}
    s = sorted(values)
    p95 = s[min(len(s) - 1, max(0, round(0.95 * len(s) + 0.5) - 1))]
    return {"n": len(s), "p50": round(statistics.median(s), 1), "p95": round(p95, 1)}
