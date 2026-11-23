"""The chat workflow as a fixed LangGraph graph (ADR-002), Phase 5 scope.

    condense -> route -+-> summarise ---------------------------------+
                       |                                                +-> finalize
                       +-> cache_lookup -+-> (hit) ----------------------+
                                         +-> retrieve (+ gate) -+-> generate +
                                                                +-> refuse --+

- condense: only when the thread has earlier turns, the LLM rewrites a follow-up ("what's the
  late fee for that?") into a standalone question; everything after works on that question.
- route: "summarise <document>" goes to map-reduce; everything else is a question.
  (Phase 6 replaces this rule with the embedding router and adds the web-search agent.)
- cache_lookup: Redis, keyed per user and KB versions (app/cache/answer_cache.py).
- gate: answerability decision from reranker features (app/retrieval/gate.py), no LLM call.
- generate: the LLM answers from numbered passages and cites them; tokens stream out.
- finalize: stores the turn in the thread's message history (checkpointed in Postgres) and
  caches grounded answers.

Nodes talk to the client through LangGraph's stream writer: {"type": "token" | "route" |
"sources", ...}; the API turns those into SSE events. The user's identity arrives in
config["configurable"] from the verified JWT, never from the message.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from app.agent import prompts
from app.agent.summarise import find_document, summarise_document
from app.api.deps import AuthUser
from app.cache import answer_cache
from app.core.config import Settings
from app.retrieval.gate import Gate, features
from app.retrieval.retriever import Passage, RetrievalConfig, Retriever
from app.services.kb import get_kb_version, scope_key

MAX_PASSAGE_CHARS = 3000  # ~750 tokens each; 5 passages + prompt fit in an 8k context
HISTORY_TURNS = 3
SUMMARISE = re.compile(
    r"^\s*(please\s+)?(summari[sz]e|give\s+(me\s+)?a\s+summary\s+of|summary\s+of)\b", re.I
)
CITATION = re.compile(r"\[(\d{1,2})\]")
# A message needs rewriting only if it points back at the conversation. Skipping the LLM call
# otherwise saves seconds per turn and keeps the cache key equal to the user's own wording.
REFERS_BACK = re.compile(
    r"\b(it|its|that|this|these|those|they|them|their|there|he|she|his|her|same|above|"
    r"previous|earlier|former|latter)\b|^\s*(and|also|but|so|then|what about|how about)\b",
    re.I,
)


def needs_condense(message: str) -> bool:
    return bool(REFERS_BACK.search(message)) or len(message.split()) < 4


class ChatState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    question: str
    standalone: str
    route: str  # question | summarise | cache | refused
    passages: list[dict[str, Any]]
    gate: dict[str, Any]
    answer: str
    sources: list[dict[str, Any]]
    cache_hit: bool
    cache_key: str


@dataclass
class ChatDeps:
    settings: Settings
    llm: Any
    retriever: Retriever
    gate: Gate
    redis: Any
    sessionmaker: Callable[[], Any]


def new_turn(question: str) -> dict[str, Any]:
    """Graph input for one user message; resets the per-turn fields kept in the checkpoint."""
    return {
        "messages": [HumanMessage(question)],
        "question": question,
        "standalone": question,
        "route": "",
        "passages": [],
        "gate": {},
        "answer": "",
        "sources": [],
        "cache_hit": False,
        "cache_key": "",
    }


def caller(config: RunnableConfig) -> AuthUser:
    c = config["configurable"]
    return AuthUser(uuid.UUID(c["user_id"]), "", "", c["role"])


def passage_dict(p: Passage) -> dict[str, Any]:
    return {
        "document_id": str(p.document_id),
        "title": p.filename,
        "kb": p.scope,
        "page": p.page,
        "heading": p.heading,
        "context": p.context[:MAX_PASSAGE_CHARS],
    }


def source_of(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("kb", "document_id", "title", "page", "heading")}


def build_graph(deps: ChatDeps, checkpointer: Any = None) -> Any:
    async def stream_llm(messages: list[Any]) -> str:
        write = get_stream_writer()
        out = []
        async for chunk in deps.llm.astream(messages):
            text = chunk.content if isinstance(chunk.content, str) else ""
            if text:
                out.append(text)
                write({"type": "token", "text": text})
        return "".join(out).strip()

    async def condense(state: ChatState) -> dict[str, Any]:
        history = state["messages"][:-1][-2 * HISTORY_TURNS :]
        if not any(isinstance(m, AIMessage) for m in history) or not needs_condense(
            state["question"]
        ):
            return {"standalone": state["question"]}
        lines = [
            f"{'User' if isinstance(m, HumanMessage) else 'Assistant'}: {m.content}"
            for m in history
        ]
        reply = await deps.llm.ainvoke(
            [
                SystemMessage(prompts.CONDENSE_SYSTEM),
                HumanMessage(
                    prompts.CONDENSE_USER.format(
                        history="\n".join(lines), question=state["question"]
                    )
                ),
            ]
        )
        text = str(reply.content).strip().strip('"') or state["question"]
        return {"standalone": text}

    def route(state: ChatState) -> dict[str, Any]:
        # the user's own words decide the intent; the rewrite only resolves "it"/"that"
        wants_summary = SUMMARISE.match(state["question"]) or SUMMARISE.match(state["standalone"])
        r = "summarise" if wants_summary else "question"
        get_stream_writer()({"type": "route", "route": r})
        return {"route": r}

    async def cache_lookup(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        async with deps.sessionmaker() as db:
            versions = {
                scope_key(s): await get_kb_version(db, scope_key(s))
                for s in deps.retriever.scopes(user)
            }
        key = answer_cache.cache_key(
            user.id,
            state["standalone"],
            versions,
            deps.settings.llm_model,
            prompts.PROMPT_VERSION,
        )
        hit = await answer_cache.get(deps.redis, key)
        if hit is None:
            return {"cache_key": key}
        write = get_stream_writer()
        write({"type": "route", "route": "cache"})
        write({"type": "token", "text": hit.answer})
        write({"type": "sources", "sources": hit.sources})
        return {
            "cache_key": key,
            "cache_hit": True,
            "route": "cache",
            "answer": hit.answer,
            "sources": hit.sources,
        }

    async def retrieve(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        async with deps.sessionmaker() as db:
            passages = await deps.retriever.retrieve(
                db, caller(config), state["standalone"], RetrievalConfig()
            )
        feats = features(passages)
        return {
            "passages": [passage_dict(p) for p in passages],
            "gate": {
                "features": feats,
                "score": deps.gate.score(feats),
                "answerable": deps.gate.answerable(feats),
            },
        }

    async def generate(state: ChatState) -> dict[str, Any]:
        passages = state["passages"]
        context = "\n\n".join(
            f"[{i}] ({'Global' if p['kb'] == 'global' else 'Your private'} KB | {p['title']}"
            f"{' | page ' + str(p['page']) if p['page'] else ''})\n{p['context']}"
            for i, p in enumerate(passages, start=1)
        )
        answer = await stream_llm(
            [
                SystemMessage(prompts.ANSWER_SYSTEM),
                HumanMessage(
                    prompts.ANSWER_USER.format(context=context, question=state["standalone"])
                ),
            ]
        )
        if answer.startswith(prompts.REFUSAL[:20]):  # the LLM itself found no answer
            return {"answer": prompts.REFUSAL, "route": "refused", "sources": []}
        cited = sorted({int(n) for n in CITATION.findall(answer) if 1 <= int(n) <= len(passages)})
        used = [passages[n - 1] for n in cited] or passages[:3]
        sources = [source_of(p) for p in used]
        get_stream_writer()({"type": "sources", "sources": sources})
        return {"answer": answer, "sources": sources}

    def refuse(state: ChatState) -> dict[str, Any]:
        get_stream_writer()({"type": "token", "text": prompts.REFUSAL})
        return {"answer": prompts.REFUSAL, "route": "refused", "sources": []}

    async def summarise(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        write = get_stream_writer()
        async with deps.sessionmaker() as db:
            doc, choices = await find_document(db, user, state["standalone"])
            if doc is None:
                names = ", ".join(choices[:10]) or "none yet"
                text = f"Which document should I summarise? Your documents: {names}."
                write({"type": "token", "text": text})
                return {"answer": text, "sources": []}
            answer = await summarise_document(db, deps.llm, doc, stream_llm)
        sources = [
            {
                "kb": doc.scope,
                "document_id": str(doc.id),
                "title": doc.filename,
                "page": None,
                "heading": "",
            }
        ]
        write({"type": "sources", "sources": sources})
        return {"answer": answer, "sources": sources}

    async def finalize(state: ChatState) -> dict[str, Any]:
        if (
            state.get("route") == "question"
            and not state.get("cache_hit")
            and state.get("cache_key")
            and state.get("answer")
        ):
            await answer_cache.put(
                deps.redis,
                state["cache_key"],
                answer_cache.CachedAnswer(state["answer"], state["sources"]),
            )
        return {"messages": [AIMessage(state.get("answer", ""))]}

    g = StateGraph(ChatState)
    for name, fn in [
        ("condense", condense),
        ("route", route),
        ("cache_lookup", cache_lookup),
        ("retrieve", retrieve),
        ("generate", generate),
        ("refuse", refuse),
        ("summarise", summarise),
        ("finalize", finalize),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "condense")
    g.add_edge("condense", "route")
    g.add_conditional_edges(
        "route", lambda s: s["route"], {"summarise": "summarise", "question": "cache_lookup"}
    )
    g.add_conditional_edges(
        "cache_lookup",
        lambda s: "hit" if s.get("cache_hit") else "miss",
        {"hit": "finalize", "miss": "retrieve"},
    )
    g.add_conditional_edges(
        "retrieve",
        lambda s: "yes" if s["gate"]["answerable"] else "no",
        {"yes": "generate", "no": "refuse"},
    )
    for n in ("generate", "refuse", "summarise"):
        g.add_edge(n, "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)
