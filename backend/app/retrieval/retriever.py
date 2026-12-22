"""Hybrid retriever (ARCHITECTURE.md section 2, step 4).

For one question from one user:
1. Scopes: the global KB, plus the caller's own private KB if they are faculty, plus the
   project's files when the chat is in one of their projects (ADR-025). The scopes come from the
   AuthUser and a project row they own only (ADR-004), so another user's index is never opened.
2. In parallel, per scope: dense search (BGE-M3 -> Chroma) and keyword search (bm25s).
3. Reciprocal Rank Fusion of all rankings -> top `fused_k`.
4. Drop chunks whose document is gone or not ready (a deleted document's purge may still be
   queued), checked against Postgres with the same owner rule as the documents API.
5. Cross-encoder rerank -> best first.
6. Parent expansion: keep the best chunk per section and attach the whole section text, so the
   LLM sees complete rules rather than a 300-token slice.
Every stage can be switched off for the ablation in eval/run_retrieval.py.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthUser
from app.db.models import Document, Section
from app.retrieval.fusion import rrf
from app.retrieval.scope import KbScope
from app.retrieval.stores.bm25_store import Bm25Index
from app.retrieval.stores.chroma_store import ChromaStore
from app.services.kb import get_kb_version, readable_documents, readable_scopes


@dataclass(frozen=True)
class RetrievalConfig:
    dense: bool = True
    sparse: bool = True
    rerank: bool = True
    parent_expansion: bool = True
    per_source_k: int = 20  # candidates from each (scope, method) list
    fused_k: int = 20  # candidates kept after fusion, i.e. what the reranker sees
    top_n: int = 5
    rrf_k: int = 60


@dataclass
class Passage:
    chunk_id: str
    document_id: uuid.UUID
    filename: str
    scope: str  # global | private | project
    page: int | None
    heading: str
    text: str  # the matched chunk (heading path + body)
    section_id: uuid.UUID | None
    fused_score: float
    rerank_score: float | None = None
    section_text: str | None = None  # filled by parent expansion
    sources: list[str] = field(default_factory=list)  # e.g. ["dense:global", "bm25:private"]

    @property
    def context(self) -> str:
        """What the LLM should read: the whole section if expanded, else the chunk."""
        if self.section_text is None:
            return self.text
        return f"{self.heading}\n{self.section_text}" if self.heading else self.section_text


class Bm25Cache:
    """Per-process cache of BM25 indexes, reloaded when the scope's KB version changes."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._cache: dict[str, tuple[int, Bm25Index | None]] = {}

    def get(self, collection: str, version: int) -> Bm25Index | None:
        cached = self._cache.get(collection)
        if cached is None or cached[0] != version:
            cached = (version, Bm25Index.load(self.root, collection))
            self._cache[collection] = cached
        return cached[1]


class Retriever:
    def __init__(
        self,
        chroma: ChromaStore,
        bm25: Bm25Cache,
        embed_query: Callable[[str], Any],
        rerank: Callable[[str, list[str]], list[float]] | None,
    ) -> None:
        self.chroma = chroma
        self.bm25 = bm25
        self.embed_query = embed_query
        self.rerank = rerank

    @staticmethod
    def scopes(user: AuthUser, project_id: uuid.UUID | None = None) -> list[KbScope]:
        return readable_scopes(user.id, user.is_admin, project_id)

    async def retrieve(
        self,
        db: AsyncSession,
        user: AuthUser,
        query: str,
        cfg: RetrievalConfig | None = None,
        project_id: uuid.UUID | None = None,
    ) -> list[Passage]:
        """`project_id` must be a project the caller owns (the chat route checks the thread)."""
        cfg = cfg or RetrievalConfig()
        if not query.strip() or not (cfg.dense or cfg.sparse):
            return []
        scopes = self.scopes(user, project_id)
        versions = {s: await get_kb_version(db, s.key) for s in scopes}
        qvec = await asyncio.to_thread(self.embed_query, query) if cfg.dense else None

        jobs: list[tuple[str, KbScope, Any]] = []
        for s in scopes:
            name = s.collection
            if cfg.dense:
                jobs.append(
                    ("dense", s, asyncio.to_thread(self.chroma.query, name, qvec, cfg.per_source_k))
                )
            if cfg.sparse:
                index = self.bm25.get(name, versions[s])
                if index is not None:
                    jobs.append(
                        ("bm25", s, asyncio.to_thread(index.search, query, cfg.per_source_k))
                    )
        results = await asyncio.gather(*(j[2] for j in jobs))

        texts: dict[str, tuple[str, dict[str, Any], KbScope]] = {}
        rankings: list[list[str]] = []
        tags: dict[str, list[str]] = {}
        for (method, s, _), hits in zip(jobs, results, strict=True):
            label = f"{method}:{s.kind}"
            ranking = []
            for h in hits:
                ranking.append(h.id)
                tags.setdefault(h.id, []).append(label)
                if method == "dense":
                    texts[h.id] = (h.text, h.metadata, s)
                else:
                    texts.setdefault(h.id, ("", {}, s))
            rankings.append(ranking)

        fused = rrf(rankings, cfg.rrf_k)[: cfg.fused_k]
        await self._fill_missing_texts(fused, texts)
        passages = await self._live_passages(db, user, project_id, fused, texts, tags)

        if cfg.rerank and self.rerank is not None and passages:
            scores = await asyncio.to_thread(self.rerank, query, [p.text for p in passages])
            for p, sc in zip(passages, scores, strict=True):
                p.rerank_score = sc
            passages.sort(key=lambda p: -(p.rerank_score or 0.0))

        if cfg.parent_expansion:
            passages = await self._expand(db, passages)
        return passages[: cfg.top_n]

    async def _fill_missing_texts(
        self,
        fused: list[tuple[str, float]],
        texts: dict[str, tuple[str, dict[str, Any], KbScope]],
    ) -> None:
        """BM25 returns ids only; fetch their text and metadata from Chroma per scope."""
        missing: dict[KbScope, list[str]] = {}
        for cid, _ in fused:
            text, _, s = texts[cid]
            if not text:
                missing.setdefault(s, []).append(cid)
        for s, ids in missing.items():
            got = await asyncio.to_thread(self.chroma.get, s.collection, ids)
            for cid, (text, meta) in got.items():
                texts[cid] = (text, meta, s)

    async def _live_passages(
        self,
        db: AsyncSession,
        user: AuthUser,
        project_id: uuid.UUID | None,
        fused: list[tuple[str, float]],
        texts: dict[str, tuple[str, dict[str, Any], KbScope]],
        tags: dict[str, list[str]],
    ) -> list[Passage]:
        doc_ids = set()
        for cid, _ in fused:
            meta = texts[cid][1]
            if meta.get("document_id"):
                doc_ids.add(uuid.UUID(meta["document_id"]))
        if not doc_ids:
            return []
        owner_rule = readable_documents(user.id, user.is_admin, project_id)
        rows = await db.execute(
            select(Document.id, Document.filename, Document.scope).where(
                Document.id.in_(doc_ids), Document.status == "ready", owner_rule
            )
        )
        live = {r.id: (r.filename, r.scope) for r in rows}
        out = []
        for cid, score in fused:
            text, meta, _ = texts[cid]
            if not text or not meta.get("document_id"):
                continue
            did = uuid.UUID(meta["document_id"])
            if did not in live:
                continue
            filename, scope = live[did]
            out.append(
                Passage(
                    chunk_id=cid,
                    document_id=did,
                    filename=filename,
                    scope=scope,
                    page=meta.get("page"),
                    heading=meta.get("heading", ""),
                    text=text,
                    section_id=uuid.UUID(meta["section_id"]) if meta.get("section_id") else None,
                    fused_score=score,
                    sources=tags.get(cid, []),
                )
            )
        return out

    async def _expand(self, db: AsyncSession, passages: list[Passage]) -> list[Passage]:
        best: dict[Any, Passage] = {}
        for p in passages:  # already best-first
            key = p.section_id or p.chunk_id
            best.setdefault(key, p)
        kept = list(best.values())
        ids = [p.section_id for p in kept if p.section_id]
        if not ids:
            return kept
        rows = await db.execute(select(Section.id, Section.text).where(Section.id.in_(ids)))
        sections = {r.id: r.text for r in rows}
        return [
            replace(p, section_text=sections.get(p.section_id)) if p.section_id else p for p in kept
        ]
