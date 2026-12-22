"""Retrieval evaluation over the golden set.

Each pipeline turns the rendered corpus into chunks and ranks them for a question. Retrieval is
scoped like the product: global documents plus the asking user's own private documents. Only
answerable items with labelled sections are scored; isolation probes are checked for leaks.

Pipelines:
  baseline  v1-like: per-page fixed 500-character chunks (no overlap, cuts words), BGE-M3 dense
            cosine similarity, in memory. No OCR, no BM25, no reranker.
  dense, hybrid, rerank, full
            The live retriever (app/retrieval/retriever.py) over the ingested dev stack
            (scripts.ingest_sample), with stages switched on one by one for the ablation.
  chunks150, chunks300, chunks500
            Chunk-size ablation in memory: the app's loader (with OCR) and chunker at that
            child size, then the same steps as "full" (dense + BM25 per scope, RRF, rerank,
            best chunk per section). No dev databases are touched.

Usage, from backend/ (corpus rendered and ingested, golden set built, docker compose up):
    uv run python -m eval.run_retrieval --pipeline baseline
    uv run python -m eval.run_retrieval --pipeline dense hybrid rerank full
    uv run python -m eval.run_retrieval --pipeline chunks150 chunks300 chunks500
Writes eval/reports/retrieval_<pipeline>_<UTC timestamp>.json and prints Markdown rows.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import statistics
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval.corpus_text import CORPUS_OUT, DocText, load_doc_texts
from eval.metrics import Target, hits_for_chunk, mean_scores, score_ranking

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN = EVAL_DIR / "datasets" / "golden.jsonl"
REPORTS = EVAL_DIR / "reports"


@dataclass(frozen=True)
class Chunk:
    doc: str
    start: int
    end: int
    text: str
    page: int | None
    sections: tuple[str, ...]
    group: str = ""  # section key for "best chunk per section" (chunk-size ablation)


def fixed_page_chunks(docs: list[DocText], size: int = 500) -> list[Chunk]:
    """v1 chunking: each page cut into `size`-character pieces, ignoring words and structure."""
    chunks = []
    for d in docs:
        for page, start, end in d.pages():
            for s in range(start, end, size):
                e = min(s + size, end)
                text = d.text[s:e].strip()
                if text:
                    chunks.append(Chunk(d.id, s, e, text, page, tuple(d.sections_between(s, e))))
    return chunks


class DenseIndex:
    """Exact cosine search over normalised BGE-M3 embeddings (in memory)."""

    def __init__(self, chunks: list[Chunk], model_name: str, device: str) -> None:
        import torch
        from sentence_transformers import SentenceTransformer

        dtype = torch.float16 if device == "cuda" else torch.float32
        self.model = SentenceTransformer(
            model_name, device=device, model_kwargs={"torch_dtype": dtype}
        )
        self.model.max_seq_length = 512
        self.chunks = chunks
        self.matrix = self.model.encode(
            [c.text for c in chunks], batch_size=16, normalize_embeddings=True
        )

    def search(self, query: str, allowed: set[str], top_k: int) -> list[int]:
        import numpy as np

        q = self.model.encode([query], normalize_embeddings=True)[0]
        scores = self.matrix @ q
        mask = np.array([c.doc in allowed for c in self.chunks])
        scores = np.where(mask, scores, -np.inf)
        order = np.argsort(-scores)[:top_k]
        return [int(i) for i in order if np.isfinite(scores[i])]


@dataclass
class Pipeline:
    name: str
    description: str
    build: Callable[[list[DocText], argparse.Namespace], tuple[list[Chunk], Any]]


def build_baseline(docs: list[DocText], args: argparse.Namespace) -> tuple[list[Chunk], Any]:
    chunks = fixed_page_chunks(docs, 500)
    return chunks, DenseIndex(chunks, args.embedder, args.device)


class HybridIndex:
    """In-memory copy of the live retrieval for the chunk-size ablation: per scope (global, the
    asker's private docs) dense top 20 + BM25 top 20 (the app's bm25s index), RRF k=60, rerank
    the fused top 20 with the cross-encoder, keep the best chunk per section (as parent
    expansion does)."""

    def __init__(self, chunks: list[Chunk], args: argparse.Namespace, scopes: dict[str, str]):
        import tempfile

        from app.retrieval.stores.bm25_store import Bm25Index, rebuild

        self.chunks, self.args = chunks, args
        self.dense = DenseIndex(chunks, args.embedder, args.device)
        self.scope_of_doc = scopes  # doc id -> "global" or the owner
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.bm25: dict[str, Any] = {}
        for scope in set(scopes.values()):
            ids = [str(i) for i, c in enumerate(chunks) if scopes[c.doc] == scope]
            rebuild(root, scope, ids, [chunks[int(i)].text for i in ids])
            self.bm25[scope] = Bm25Index.load(root, scope)

    def search(self, query: str, allowed: set[str], top_k: int) -> list[int]:
        from app.ml import registry
        from app.retrieval.fusion import rrf

        rankings = []
        for scope in {self.scope_of_doc[d] for d in allowed}:
            in_scope = {d for d in allowed if self.scope_of_doc[d] == scope}
            rankings.append([str(i) for i in self.dense.search(query, in_scope, 20)])
            rankings.append([h.id for h in self.bm25[scope].search(query, 20)])
        fused = [int(cid) for cid, _ in rrf(rankings, k=60)[:20]]
        scores = registry.rerank_scores(
            query, [self.chunks[i].text for i in fused], self.args.reranker, self.args.device
        )
        best: dict[str, int] = {}
        for _, i in sorted(zip(scores, fused, strict=True), key=lambda t: -t[0]):
            best.setdefault(self.chunks[i].group, i)
        return list(best.values())[:top_k]


def chunked_pipeline(tokens: int) -> Pipeline:
    overlap = round(tokens / 6)  # the live setting is 300 / 50

    def build(docs: list[DocText], args: argparse.Namespace) -> tuple[list[Chunk], Any]:
        from app.core.config import get_settings
        from app.ingestion.chunking import build_sections, split_children
        from app.ingestion.loaders import DOCX, PDF, load
        from app.ml import registry

        count = registry.token_counter(args.embedder)
        manifest = json.loads((CORPUS_OUT / "manifest.json").read_text(encoding="utf-8"))
        chunks = []
        for e in manifest:
            mime = DOCX if e["format"] == "docx" else PDF  # pdf or scanned_pdf
            sections = build_sections(load(CORPUS_OUT / e["path"], mime, get_settings().ocr_dpi))
            path_of = {s.position: s.path_text for s in sections}
            for c in split_children(sections, count, tokens, overlap):
                chunks.append(
                    Chunk(
                        e["id"], c.index, c.index, c.text, c.page,
                        section_of(path_of[c.section_position]),
                        group=f"{e['id']}#{c.section_position}",
                    )
                )  # fmt: skip
        scopes = {e["id"]: e["owner"] or "global" for e in manifest}
        return chunks, HybridIndex(chunks, args, scopes)

    return Pipeline(
        f"chunks{tokens}",
        f"in-memory full pipeline (hybrid, rerank, best chunk per section), "
        f"{tokens}-token chunks, {overlap} overlap",
        build,
    )


PIPELINES = {
    "baseline": Pipeline(
        "baseline", "v1-like: per-page 500-char chunks, BGE-M3 dense", build_baseline
    ),
    **{f"chunks{n}": chunked_pipeline(n) for n in (150, 300, 500)},
}


def load_golden(path: Path = GOLDEN) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"{path} not found. Build it: uv run python -m eval.build_golden")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def allowed_docs(docs: list[DocText], user: str) -> set[str]:
    return {d.id for d in docs if d.scope == "global" or d.owner == user}


@dataclass(frozen=True)
class Ranked:
    doc: str  # corpus document id
    sections: tuple[str, ...]
    page: int | None


def score_items(
    golden: list[dict[str, Any]],
    doc_format: dict[str, str],
    doc_owner: dict[str, str | None],
    search: Callable[[dict[str, Any]], list[Ranked]],
    k: int = 5,
) -> dict[str, Any]:
    rows, details, latencies = [], [], []
    by_style: dict[str, list[dict[str, float]]] = defaultdict(list)
    by_format: dict[str, list[dict[str, float]]] = defaultdict(list)
    leaks = 0
    for item in golden:
        t = time.perf_counter()
        ranked = search(item)
        latencies.append((time.perf_counter() - t) * 1000)
        leaks += sum(1 for r in ranked if doc_owner.get(r.doc) not in (None, item["user"]))
        if not item["answerable"] or not item["relevant"]:
            continue
        targets = [Target(r["doc"], r["section"], r["grade"]) for r in item["relevant"]]
        ranked_hits = [hits_for_chunk(r.doc, r.sections, targets) for r in ranked]
        s = score_ranking(ranked_hits, targets, k=k, k_rank=10)
        rows.append(s)
        by_style[item.get("style", "?")].append(s)
        main_doc = next(r["doc"] for r in item["relevant"] if r["grade"] == 2)
        by_format[doc_format[main_doc]].append(s)
        details.append(
            {
                "id": item["id"],
                "scores": s,
                "first_hit_rank": next((n for n, h in enumerate(ranked_hits, 1) if h), None),
                "top5": [
                    {"doc": r.doc, "page": r.page, "sections": list(r.sections)} for r in ranked[:5]
                ],
            }
        )
    return {
        "items_scored": len(rows),
        "items_total": len(golden),
        "retrieval_ms_p50": round(statistics.median(latencies), 1),
        "retrieval_ms_p95": round(statistics.quantiles(latencies, n=20)[18], 1),
        "isolation_leaks": leaks,
        "overall": mean_scores(rows),
        "by_style": {k: {"n": len(v), **mean_scores(v)} for k, v in sorted(by_style.items())},
        "by_format": {k: {"n": len(v), **mean_scores(v)} for k, v in sorted(by_format.items())},
        "items": details,
    }


def evaluate(pipeline: Pipeline, args: argparse.Namespace) -> dict[str, Any]:
    docs = load_doc_texts()
    golden = load_golden()
    t0 = time.perf_counter()
    chunks, index = pipeline.build(docs, args)
    build_s = round(time.perf_counter() - t0, 1)

    def search(item: dict[str, Any]) -> list[Ranked]:
        ranked = index.search(item["question"], allowed_docs(docs, item["user"]), args.top_k)
        return [Ranked(chunks[i].doc, chunks[i].sections, chunks[i].page) for i in ranked]

    scores = score_items(
        golden, {d.id: d.format for d in docs}, {d.id: d.owner for d in docs}, search
    )
    return {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "pipeline": pipeline.name,
        "description": pipeline.description,
        "config": {
            "embedder": args.embedder,
            "device": args.device,
            "top_k": args.top_k,
            "golden": str(GOLDEN.relative_to(EVAL_DIR.parent)),
        },
        "corpus": {
            "documents": len(docs),
            "chunks": len(chunks),
            "docs_without_text": [d.id for d in docs if len(d.text) < 50],
        },
        "index_build_s": build_s,
        **scores,
    }


# ---- live pipelines: the real retriever over the ingested dev stack ------------------------

SECTION_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.?\s")
LIVE_NAMES = [
    "dense", "hybrid", "rerank", "full", "dense_rerank", "full_pool40",
    "effort_low", "effort_medium", "effort_high",
]  # fmt: skip


def live_configs() -> dict[str, tuple[str, Any]]:
    from app.retrieval.retriever import RetrievalConfig  # lazy: baseline needs no app imports

    return {
        "dense": (
            "structure-aware chunks + OCR, BGE-M3 dense only",
            RetrievalConfig(sparse=False, rerank=False, parent_expansion=False, top_n=10),
        ),
        "hybrid": (
            "+ BM25 (bm25s), RRF k=60",
            RetrievalConfig(rerank=False, parent_expansion=False, top_n=10),
        ),
        "rerank": (
            "+ bge-reranker-v2-m3 over the fused top 20",
            RetrievalConfig(parent_expansion=False, top_n=10),
        ),
        "full": (
            "+ parent expansion (best chunk per section)",
            RetrievalConfig(top_n=10),
        ),
        # variants for choosing the design (ADR)
        "dense_rerank": (
            "dense only + rerank + parent expansion (no BM25)",
            RetrievalConfig(sparse=False, top_n=10),
        ),
        # ADR-025 effort levels, exactly as the chat graph configures them; scored at
        # k = passages the LLM receives (3 / 5 / 8)
        **{
            f"effort_{level}": (f"effort {level}: fused top {c.fused_k}, {c.top_n} to the LLM", c)
            for level, c in effort_configs().items()
        },
        "full_pool40": (
            "full, reranking the fused top 40 instead of 20",
            RetrievalConfig(top_n=10, fused_k=40),
        ),
    }


def effort_configs() -> dict[str, Any]:
    from app.agent.graph import EFFORT_RETRIEVAL

    return EFFORT_RETRIEVAL


def section_of(heading_path: str) -> tuple[str, ...]:
    last = heading_path.rsplit(" > ", 1)[-1] if heading_path else ""
    m = SECTION_NUMBER.match(last)
    return (m.group(1),) if m else ()


def evaluate_live(names: list[str], args: argparse.Namespace) -> list[dict[str, Any]]:
    import asyncio

    return asyncio.run(_evaluate_live(names, args))


async def _evaluate_live(names: list[str], args: argparse.Namespace) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from app.api.deps import AuthUser
    from app.core.config import get_settings
    from app.db.models import Document, User
    from app.db.session import create_engine, create_sessionmaker
    from app.ml import registry
    from app.retrieval.retriever import Bm25Cache, Retriever
    from app.retrieval.stores.chroma_store import ChromaStore
    from scripts.seed_users import SEED_USERS

    settings = get_settings()
    device = registry.resolve_device(args.device)
    manifest = json.loads((CORPUS_OUT / "manifest.json").read_text(encoding="utf-8"))
    doc_format = {e["id"]: e["format"] for e in manifest}
    doc_owner = {e["id"]: e["owner"] for e in manifest}
    golden = load_golden()

    engine = create_engine(settings)
    sessions = create_sessionmaker(engine)
    retriever = Retriever(
        ChromaStore(settings.chroma_url, settings.chroma_database),
        Bm25Cache(settings.bm25_dir),
        lambda q: registry.embed([q], args.embedder, device)[0],
        lambda q, texts: registry.rerank_scores(q, texts, args.reranker, device),
    )
    reports = []
    try:
        async with sessions() as db:
            users = {}
            for su in SEED_USERS:
                u = await db.scalar(select(User).where(User.email == su.email))
                if u is None:
                    raise SystemExit("Seed users missing: run scripts.ingest_sample first")
                users[su.corpus_owner or "admin"] = AuthUser(u.id, u.email, u.name, u.role)
            stems = {
                r.id: Path(r.filename).stem
                for r in await db.execute(select(Document.id, Document.filename))
            }
            # warm up the models so the first item's latency is not the model load time
            await retriever.retrieve(db, users["faculty_mehta"], "warm up")
            for name in names:
                description, cfg = live_configs()[name]
                results: dict[str, list[Ranked]] = {}
                timings: list[float] = []
                for item in golden:
                    t = time.perf_counter()
                    passages = await retriever.retrieve(
                        db, users[item["user"]], item["question"], cfg
                    )
                    timings.append((time.perf_counter() - t) * 1000)
                    results[item["id"]] = [
                        Ranked(stems.get(p.document_id, "?"), section_of(p.heading), p.page)
                        for p in passages
                    ]
                k = cfg.top_n if name.startswith("effort_") else 5
                scores = score_items(
                    golden, doc_format, doc_owner, lambda it, r=results: r[it["id"]], k=k
                )
                scores["k"] = k
                scores["retrieval_ms_p50"] = round(statistics.median(timings), 1)
                scores["retrieval_ms_p95"] = round(statistics.quantiles(timings, n=20)[18], 1)
                reports.append(
                    {
                        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
                        "pipeline": name,
                        "description": description,
                        "config": {
                            "embedder": args.embedder,
                            "reranker": args.reranker if cfg.rerank else None,
                            "device": device,
                            "retrieval": dataclasses.asdict(cfg),
                            "chroma_database": settings.chroma_database,
                            "golden": str(GOLDEN.relative_to(EVAL_DIR.parent)),
                        },
                        **scores,
                    }
                )
    finally:
        await engine.dispose()
    return reports


def markdown_row(r: dict[str, Any]) -> str:
    o, k = r["overall"], r.get("k", 5)
    cells = [
        r["date"],
        f"{r['pipeline']}: {r['description']}" + (f" (scored at k={k})" if k != 5 else ""),
        f"{o[f'recall@{k}']:.3f}",
        f"{o[f'precision@{k}']:.3f}",
        f"{o['mrr@10']:.3f}",
        f"{o['ndcg@10']:.3f}",
        f"{r['retrieval_ms_p50']}",
    ]
    return "| " + " | ".join(cells) + " |"


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--pipeline", nargs="+", choices=[*sorted(PIPELINES), *LIVE_NAMES], default=["baseline"]
    )
    p.add_argument("--embedder", default="BAAI/bge-m3")
    p.add_argument("--reranker", default="BAAI/bge-reranker-v2-m3")
    p.add_argument("--device", default="cuda")
    p.add_argument("--top-k", type=int, default=10)
    args = p.parse_args()

    reports = [evaluate(PIPELINES[n], args) for n in args.pipeline if n in PIPELINES]
    live = [n for n in args.pipeline if n in LIVE_NAMES]
    if live:
        reports += evaluate_live(live, args)

    REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    rows = []
    for report in reports:
        out = REPORTS / f"retrieval_{report['pipeline']}_{stamp}.json"
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(
            f"\n== {report['pipeline']}: scored {report['items_scored']} of "
            f"{report['items_total']}, isolation leaks {report['isolation_leaks']}"
        )
        kk = report.get("k", 5)
        for group in ("by_style", "by_format"):
            for name, v in report[group].items():
                print(
                    f"  {group[3:]:6} {name:12} n={v['n']:3} recall@{kk}={v[f'recall@{kk}']:.3f} "
                    f"mrr@10={v['mrr@10']:.3f}"
                )
        print(f"report: {out}")
        rows.append(markdown_row(report))
    print()
    print("\n".join(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
