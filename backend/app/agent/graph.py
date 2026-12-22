"""The chat workflow as a fixed LangGraph graph (ADR-002).

    condense -> route -+-> remember ----------------------------------------------+
                       +-> small_talk --------------------------------------------+
                       +-> summarise -(no match, router-chosen)-> cache_lookup     |
                       +-> cache_lookup -+-> (hit) -----------------------------+  |
                                         +-> retrieve (+gate) -+-> generate ----+--+-> finalize
                                                               |      | (LLM refused)  |
                                                               +------+-> agent         |
                                agent (LLM picks one tool) -+-> web_permission -> web_answer
                                                            +-> list_documents ---------+
                                                            +-> summarise                |
                                                            +-> refuse -----------------+

- condense: only for follow-ups that refer back; rewrites them into a standalone question.
  Also loads the user's saved preferences (LangGraph Store).
- route: embedding router (ADR-007) on the user's own words: question / summarise /
  small_talk, plus explicit "remember ..." commands.
- cache_lookup -> retrieve -> gate -> generate: Phase 5 path (ADR-023, ADR-024).
- agent: runs only when the documents have no answer. qwen3 picks web_search,
  list_my_documents or summarize_document by function calling, or none. It never sees
  retrieved document text, so instructions hidden in documents cannot steer it.
- web_permission: PII-scrub the proposed query, check the admin switch and the user's mode;
  in "ask" mode pause the graph with interrupt() until the user answers Always / Once / Deny
  (POST /threads/{id}/permission resumes it). Every outcome is written to web_search_audit.
- web_answer: SearXNG -> local rerank of the snippets -> cited answer; never cached.

Nodes talk to the client through LangGraph's stream writer: {"type": "token" | "route" |
"sources", ...}; the API turns those into SSE events. The user's identity arrives in
config["configurable"] from the verified JWT, never from the message; so does the project id,
taken from the thread row the user owns. Effort (ADR-025) arrives with the user's message,
validated by the API, and is kept in the state so a resumed turn uses the same level.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt
from sqlalchemy import select

from app.agent import preferences, prompts
from app.agent.pii import names_in_text, only_placeholders, scrub
from app.agent.router import REMEMBER_CMD, SUMMARISE_CMD, EmbeddingRouter
from app.agent.summarise import find_document, summarise_document
from app.agent.web import WebResult
from app.api.deps import AuthUser
from app.cache import answer_cache
from app.core.config import Settings
from app.db.models import Document, Section, User
from app.retrieval.gate import Gate, features
from app.retrieval.retriever import Passage, RetrievalConfig, Retriever
from app.services import web_settings
from app.services.kb import get_kb_version, readable_documents

MAX_PASSAGE_CHARS = 3000  # ~750 tokens each; 5 passages + prompt fit in an 8k context
CONTEXT_BUDGET_CHARS = 16000  # all passages together, so 8 (high effort) still fit
# Effort levels (ADR-025): how many fused candidates the reranker sees and how many it keeps.
EFFORTS = ("low", "medium", "high")
EFFORT_RETRIEVAL = {
    "low": RetrievalConfig(fused_k=20, top_n=3),
    "medium": RetrievalConfig(),  # ADR-023: fused 20, top 5
    "high": RetrievalConfig(fused_k=40, top_n=8),
}
KB_LABEL = {"global": "Global", "private": "Your private", "project": "This project's"}
HISTORY_TURNS = 3
WEB_TOP = 4
SUMMARISE = SUMMARISE_CMD  # kept for callers and tests
CITATION = re.compile(r"\[(\d{1,2})\]")
# A message needs rewriting only if it points back at the conversation. Skipping the LLM call
# otherwise saves seconds per turn and keeps the cache key equal to the user's own wording.
REFERS_BACK = re.compile(
    r"\b(it|its|that|this|these|those|they|them|their|there|he|she|his|her|same|above|"
    r"previous|earlier|former|latter)\b|^\s*(and|also|but|so|then|what about|how about)\b",
    re.I,
)


YEAR = re.compile(r"\b(19[5-9]\d|20\d\d)\b")


def years_missing(question: str, contexts: list[str]) -> list[str]:
    """Years the question asks about that no retrieved passage mentions. The 8B model tends to
    answer "the 2026 rules" from a 2009 document; this check sends such questions to the agent
    (web search) instead. "2026-27" in a passage counts as mentioning 2026 and 2027."""
    text = " ".join(contexts)
    found = set(YEAR.findall(text))
    found |= {f"{y[:2]}{yy}" for y, yy in re.findall(r"\b(20\d\d)-(\d\d)\b", text)}
    return sorted({y for y in YEAR.findall(question) if y not in found})


def needs_condense(message: str) -> bool:
    return bool(REFERS_BACK.search(message)) or len(message.split()) < 4


# Tool schemas for the agent node (function calling). The graph executes the choice itself.
@tool
def web_search(query: str) -> str:
    """Search the public web. `query`: a short, generic search query with no personal details."""
    return query


@tool
def list_my_documents() -> str:
    """List the documents the user can ask about (global and their own)."""
    return ""


@tool
def summarize_document(document_name: str) -> str:
    """Summarise one of the user's documents. `document_name`: its name as the user said it."""
    return document_name


class ChatState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    question: str
    standalone: str
    route: str  # question | summarise | small_talk | remember | cache | refused | web
    explicit_summary: bool
    preferences: list[str]
    passages: list[dict[str, Any]]
    gate: dict[str, Any]
    answer: str
    sources: list[dict[str, Any]]
    cache_hit: bool
    cache_key: str
    tool: dict[str, Any]
    web_query: str
    permission: str
    refusal: str
    effort: str  # low | medium | high


@dataclass
class ChatDeps:
    settings: Settings
    llm: Any
    retriever: Retriever
    gate: Gate
    redis: Any
    sessionmaker: Callable[[], Any]
    router: EmbeddingRouter
    store: Any
    web_search: Callable[[str], Awaitable[list[WebResult]]]


def new_turn(question: str, effort: str = "medium") -> dict[str, Any]:
    """Graph input for one user message; resets the per-turn fields kept in the checkpoint."""
    if effort not in EFFORTS:
        raise ValueError("unknown effort level")
    return {
        "effort": effort,
        "messages": [HumanMessage(question)],
        "question": question,
        "standalone": question,
        "route": "",
        "explicit_summary": False,
        "preferences": [],
        "passages": [],
        "gate": {},
        "answer": "",
        "sources": [],
        "cache_hit": False,
        "cache_key": "",
        "tool": {},
        "web_query": "",
        "permission": "",
        "refusal": "",
    }


def caller(config: RunnableConfig) -> AuthUser:
    c = config["configurable"]
    return AuthUser(uuid.UUID(c["user_id"]), "", "", c["role"])


def project_of(config: RunnableConfig) -> uuid.UUID | None:
    """The chat's project (from the user's own thread row, set by the API), if any."""
    pid = config["configurable"].get("project_id")
    return uuid.UUID(pid) if pid else None


def effort_of(state: Any) -> str:
    effort = state.get("effort") or "medium"
    return effort if effort in EFFORTS else "medium"


def passage_dict(p: Passage, max_chars: int = MAX_PASSAGE_CHARS) -> dict[str, Any]:
    return {
        "document_id": str(p.document_id),
        "title": p.filename,
        "kb": p.scope,
        "page": p.page,
        "heading": p.heading,
        "context": p.context[:max_chars],
    }


def source_of(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("kb", "document_id", "title", "page", "heading")}


async def private_names(db: Any, user: AuthUser) -> set[str]:
    """Names the scrubber must remove: the user's own and those in their private documents."""
    names: set[str] = set()
    own = await db.scalar(select(User.name).where(User.id == user.id))
    if own:
        names |= names_in_text(own) | {own}
    if not user.is_admin:
        for text in await db.scalars(select(Section.text).where(Section.owner_id == user.id)):
            names |= names_in_text(text)
    return names


def build_graph(deps: ChatDeps, checkpointer: Any = None) -> Any:
    refusal_head = prompts.REFUSAL[:20]

    async def stream_llm(messages: list[Any], hold_refusal: bool = False) -> str:
        """Stream tokens to the client. With hold_refusal, the start of the reply is held back
        until it is clearly not the refusal sentence, so a refusal is never shown and the
        graph can hand over to the agent instead."""
        write = get_stream_writer()
        out: list[str] = []
        held = hold_refusal
        async for chunk in deps.llm.astream(messages):
            text = chunk.content if isinstance(chunk.content, str) else ""
            if not text:
                continue
            out.append(text)
            if held:
                so_far = "".join(out).lstrip()
                if len(so_far) < len(refusal_head) and refusal_head.startswith(so_far):
                    continue
                if so_far.startswith(refusal_head):
                    continue  # it is the refusal: keep holding to the end
                held = False
                write({"type": "token", "text": "".join(out)})
                continue
            write({"type": "token", "text": text})
        return "".join(out).strip()

    def with_prefs(system: str, state: ChatState) -> str:
        return system + preferences.as_prompt(state.get("preferences") or [])

    async def condense(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        prefs = [p["text"] for p in await preferences.list_prefs(deps.store, user.id)]
        history = state["messages"][:-1][-2 * HISTORY_TURNS :]
        if not any(isinstance(m, AIMessage) for m in history) or not needs_condense(
            state["question"]
        ):
            return {"standalone": state["question"], "preferences": prefs}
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
        return {"standalone": text, "preferences": prefs}

    async def route(state: ChatState) -> dict[str, Any]:
        r = await asyncio.to_thread(deps.router.route, state["question"])
        explicit = bool(SUMMARISE_CMD.match(state["question"]))
        if r == "question" and SUMMARISE_CMD.match(state["standalone"]):
            r, explicit = "summarise", True
        get_stream_writer()({"type": "route", "route": r})
        return {"route": r, "explicit_summary": explicit}

    async def remember(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        m = REMEMBER_CMD.match(state["question"])
        pref = m.group("pref") if m else state["question"]
        saved = await preferences.add_pref(deps.store, caller(config).id, pref)
        text = f"Noted. I'll remember: {saved}."
        get_stream_writer()({"type": "token", "text": text})
        return {"answer": text, "sources": []}

    async def small_talk(state: ChatState) -> dict[str, Any]:
        answer = await stream_llm(
            [
                SystemMessage(with_prefs(prompts.SMALL_TALK_SYSTEM, state)),
                HumanMessage(state["question"]),
            ]
        )
        return {"answer": answer, "sources": []}

    async def summarise(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        write = get_stream_writer()
        target = (state.get("tool") or {}).get("args", {}).get("document_name")
        explicit = state.get("explicit_summary") or bool(target)
        async with deps.sessionmaker() as db:
            doc, choices = await find_document(
                db, user, target or state["standalone"], project_of(config)
            )
            if doc is None:
                if not explicit:  # router guessed "summarise" but no document matches
                    write({"type": "route", "route": "question"})
                    return {"route": "question"}
                names = ", ".join(choices[:10]) or "none yet"
                text = f"Which document should I summarise? Your documents: {names}."
                write({"type": "token", "text": text})
                return {"answer": text, "sources": [], "route": "summarise"}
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
        return {"answer": answer, "sources": sources, "route": "summarise"}

    async def cache_lookup(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        async with deps.sessionmaker() as db:
            # a project chat adds the project's KB version, so its key differs from the same
            # question outside the project and expires when the project's files change
            versions = {
                s.key: await get_kb_version(db, s.key)
                for s in deps.retriever.scopes(user, project_of(config))
            }
        prefs_hash = hashlib.sha256("\n".join(state.get("preferences") or []).encode()).hexdigest()
        key = answer_cache.cache_key(
            user.id,
            state["standalone"],
            versions,
            deps.settings.llm_model,
            f"{prompts.PROMPT_VERSION}:{effort_of(state)}:{prefs_hash[:12]}",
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
        cfg = EFFORT_RETRIEVAL[effort_of(state)]
        async with deps.sessionmaker() as db:
            passages = await deps.retriever.retrieve(
                db, caller(config), state["standalone"], cfg, project_of(config)
            )
        feats = features(passages)
        missing = years_missing(state["standalone"], [p.context for p in passages])
        per_passage = min(MAX_PASSAGE_CHARS, CONTEXT_BUDGET_CHARS // max(len(passages), 1))
        return {
            "passages": [passage_dict(p, per_passage) for p in passages],
            "gate": {
                "features": feats,
                "score": deps.gate.score(feats),
                "answerable": deps.gate.answerable(feats) and not missing,
                "years_missing": missing,
            },
        }

    async def generate(state: ChatState) -> dict[str, Any]:
        passages = state["passages"]
        system = prompts.ANSWER_SYSTEM + prompts.EFFORT_STYLE[effort_of(state)]
        context = "\n\n".join(
            f"[{i}] ({KB_LABEL.get(p['kb'], 'Your private')} KB | {p['title']}"
            f"{' | page ' + str(p['page']) if p['page'] else ''})\n{p['context']}"
            for i, p in enumerate(passages, start=1)
        )
        answer = await stream_llm(
            [
                SystemMessage(with_prefs(system, state)),
                HumanMessage(
                    prompts.ANSWER_USER.format(context=context, question=state["standalone"])
                ),
            ],
            hold_refusal=True,
        )
        if answer.startswith(refusal_head):  # the LLM found no answer: let the agent try
            return {"route": "refused"}
        cited = sorted({int(n) for n in CITATION.findall(answer) if 1 <= int(n) <= len(passages)})
        used = [passages[n - 1] for n in cited] or passages[:3]
        sources = [source_of(p) for p in used]
        get_stream_writer()({"type": "sources", "sources": sources})
        return {"answer": answer, "sources": sources}

    async def agent(state: ChatState) -> dict[str, Any]:
        async with deps.sessionmaker() as db:
            web_on = await web_settings.web_enabled_globally(db, deps.settings)
        tools = [list_my_documents, summarize_document] + ([web_search] if web_on else [])
        reply = await deps.llm.bind_tools(tools).ainvoke(
            [SystemMessage(prompts.AGENT_SYSTEM), HumanMessage(state["standalone"])]
        )
        calls = getattr(reply, "tool_calls", None) or []
        names = {t.name for t in tools}
        call = next((c for c in calls if c["name"] in names), None)
        if call is None:
            return {"tool": {}, "refusal": prompts.REFUSAL}
        return {"tool": {"name": call["name"], "args": call.get("args") or {}}}

    async def web_permission(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        proposed = str((state.get("tool") or {}).get("args", {}).get("query") or "")
        async with deps.sessionmaker() as db:
            names = await private_names(db, user)
            enabled = await web_settings.web_enabled_globally(db, deps.settings)
            mode = await web_settings.get_web_mode(db, user.id)
        query = scrub(proposed or state["standalone"], names)
        if not enabled or only_placeholders(query):
            decision = "disabled" if not enabled else "empty"
            async with deps.sessionmaker() as db:
                await web_settings.audit(db, user.id, decision, None)
            msg = prompts.WEB_OFF if not enabled else prompts.REFUSAL
            return {"permission": decision, "refusal": msg}
        if mode == "always":
            decision = "auto"
        else:
            # Pauses the run; the API sends permission_request {request_id, query} and the
            # client resumes with "always" | "once" | "deny". Code above re-runs on resume.
            answer = interrupt({"query": query})
            decision = {"always": "approved_always", "once": "approved"}.get(answer, "denied")
        async with deps.sessionmaker() as db:
            if decision == "approved_always":
                await web_settings.set_web_mode(db, user.id, "always")
            await web_settings.audit(db, user.id, decision, None if decision == "denied" else query)
        if decision == "denied":
            return {"permission": decision, "refusal": prompts.WEB_DENIED}
        return {"permission": decision, "web_query": query}

    async def web_answer(state: ChatState) -> dict[str, Any]:
        write = get_stream_writer()
        write({"type": "route", "route": "web"})
        results = await deps.web_search(state["web_query"])
        if not results:
            write({"type": "token", "text": prompts.WEB_NOTHING})
            return {"answer": prompts.WEB_NOTHING, "sources": [], "route": "web"}
        scores = (
            await asyncio.to_thread(
                deps.retriever.rerank,
                state["standalone"],
                [f"{r.title}\n{r.snippet}" for r in results],
            )
            if deps.retriever.rerank
            else [0.0] * len(results)
        )
        top = [r for _, r in sorted(zip(scores, results, strict=True), key=lambda x: -x[0])][
            :WEB_TOP
        ]
        context = "\n\n".join(
            f"[{i}] {r.title} ({r.url})\n{r.snippet}" for i, r in enumerate(top, start=1)
        )
        answer = await stream_llm(
            [
                SystemMessage(with_prefs(prompts.WEB_ANSWER_SYSTEM, state)),
                HumanMessage(
                    prompts.WEB_ANSWER_USER.format(context=context, question=state["standalone"])
                ),
            ],
            hold_refusal=True,
        )
        if answer.startswith(refusal_head):
            write({"type": "token", "text": prompts.WEB_NOTHING})
            return {"answer": prompts.WEB_NOTHING, "sources": [], "route": "web"}
        cited = sorted({int(n) for n in CITATION.findall(answer) if 1 <= int(n) <= len(top)})
        used = [top[n - 1] for n in cited] or top[:3]
        sources = [{"kb": "web", "title": r.title, "url": r.url} for r in used]
        write({"type": "sources", "sources": sources})
        return {"answer": answer, "sources": sources, "route": "web"}

    async def list_documents(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        user = caller(config)
        rule = readable_documents(user.id, user.is_admin, project_of(config))
        async with deps.sessionmaker() as db:
            docs = list(
                await db.scalars(
                    select(Document)
                    .where(rule, Document.status == "ready")
                    .order_by(Document.scope.desc(), Document.filename)
                )
            )
        private = [d.filename for d in docs if d.scope == "private"]
        shared = [d.filename for d in docs if d.scope == "global"]
        text = (
            f"Your documents ({len(private)}): {', '.join(private) or 'none yet'}.\n"
            f"College documents ({len(shared)}): {', '.join(shared) or 'none yet'}."
        )
        if project_of(config) is not None:
            files = [d.filename for d in docs if d.scope == "project"]
            text += f"\nThis project's files ({len(files)}): {', '.join(files) or 'none yet'}."
        get_stream_writer()({"type": "token", "text": text})
        return {"answer": text, "sources": [], "route": "question"}

    def refuse(state: ChatState) -> dict[str, Any]:
        text = state.get("refusal") or prompts.REFUSAL
        get_stream_writer()({"type": "token", "text": text})
        return {"answer": text, "route": "refused", "sources": []}

    async def finalize(state: ChatState) -> dict[str, Any]:
        if (
            state.get("route") == "question"
            and not state.get("cache_hit")
            and state.get("cache_key")
            and state.get("answer")
            and state.get("passages")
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
        ("remember", remember),
        ("small_talk", small_talk),
        ("summarise", summarise),
        ("cache_lookup", cache_lookup),
        ("retrieve", retrieve),
        ("generate", generate),
        ("agent", agent),
        ("web_permission", web_permission),
        ("web_answer", web_answer),
        ("list_documents", list_documents),
        ("refuse", refuse),
        ("finalize", finalize),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "condense")
    g.add_edge("condense", "route")
    g.add_conditional_edges(
        "route",
        lambda s: s["route"],
        {
            "remember": "remember",
            "small_talk": "small_talk",
            "summarise": "summarise",
            "question": "cache_lookup",
        },
    )
    g.add_conditional_edges(
        "summarise",
        lambda s: "question" if s.get("route") == "question" else "done",
        {"question": "cache_lookup", "done": "finalize"},
    )
    g.add_conditional_edges(
        "cache_lookup",
        lambda s: "hit" if s.get("cache_hit") else "miss",
        {"hit": "finalize", "miss": "retrieve"},
    )
    g.add_conditional_edges(
        "retrieve",
        lambda s: "yes" if s["gate"]["answerable"] else "no",
        {"yes": "generate", "no": "agent"},
    )
    g.add_conditional_edges(
        "generate",
        lambda s: "agent" if s.get("route") == "refused" else "done",
        {"agent": "agent", "done": "finalize"},
    )
    g.add_conditional_edges(
        "agent",
        lambda s: (s.get("tool") or {}).get("name", "none"),
        {
            "web_search": "web_permission",
            "list_my_documents": "list_documents",
            "summarize_document": "summarise",
            "none": "refuse",
        },
    )
    g.add_conditional_edges(
        "web_permission",
        lambda s: "go" if s.get("web_query") else "stop",
        {"go": "web_answer", "stop": "refuse"},
    )
    for n in ("remember", "small_talk", "web_answer", "list_documents", "refuse"):
        g.add_edge(n, "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)
