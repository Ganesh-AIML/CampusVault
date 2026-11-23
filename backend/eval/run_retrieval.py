"""Retrieval evaluation over the golden set.

Each pipeline turns the rendered corpus into chunks and ranks them for a question. Retrieval is
scoped like the product: global documents plus the asking user's own private documents. Only
answerable items with labelled sections are scored; isolation probes are checked for leaks.

Pipelines:
  baseline  v1-like: per-page fixed 500-character chunks (no overlap, cuts words), BGE-M3 dense
            cosine similarity. No OCR, no BM25, no reranker.

Usage, from backend/ (corpus rendered, golden set built):
    uv run python -m eval.run_retrieval --pipeline baseline
Writes eval/reports/retrieval_<pipeline>_<UTC timestamp>.json and prints a Markdown row.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval.corpus_text import DocText, load_doc_texts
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


PIPELINES = {
    "baseline": Pipeline(
        "baseline", "v1-like: per-page 500-char chunks, BGE-M3 dense", build_baseline
    ),
}


def load_golden(path: Path = GOLDEN) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"{path} not found. Build it: uv run python -m eval.build_golden")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def allowed_docs(docs: list[DocText], user: str) -> set[str]:
    return {d.id for d in docs if d.scope == "global" or d.owner == user}


def evaluate(pipeline: Pipeline, args: argparse.Namespace) -> dict[str, Any]:
    docs = load_doc_texts()
    by_id = {d.id: d for d in docs}
    golden = load_golden()
    t0 = time.perf_counter()
    chunks, index = pipeline.build(docs, args)
    build_s = round(time.perf_counter() - t0, 1)

    rows, details, latencies = [], [], []
    by_style: dict[str, list[dict[str, float]]] = defaultdict(list)
    by_format: dict[str, list[dict[str, float]]] = defaultdict(list)
    leaks = 0
    for item in golden:
        allowed = allowed_docs(docs, item["user"])
        t = time.perf_counter()
        ranked = index.search(item["question"], allowed, args.top_k)
        latencies.append((time.perf_counter() - t) * 1000)
        leaks += sum(1 for i in ranked if chunks[i].doc not in allowed)
        if not item["answerable"] or not item["relevant"]:
            continue
        targets = [Target(r["doc"], r["section"], r["grade"]) for r in item["relevant"]]
        ranked_hits = [hits_for_chunk(chunks[i].doc, chunks[i].sections, targets) for i in ranked]
        s = score_ranking(ranked_hits, targets, k=5, k_rank=10)
        rows.append(s)
        by_style[item.get("style", "?")].append(s)
        main_doc = next(r["doc"] for r in item["relevant"] if r["grade"] == 2)
        by_format[by_id[main_doc].format].append(s)
        details.append(
            {
                "id": item["id"],
                "scores": s,
                "first_hit_rank": next((n for n, h in enumerate(ranked_hits, 1) if h), None),
                "top5": [
                    {"doc": chunks[i].doc, "page": chunks[i].page, "sections": chunks[i].sections}
                    for i in ranked[:5]
                ],
            }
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
        "items_scored": len(rows),
        "items_total": len(golden),
        "index_build_s": build_s,
        "retrieval_ms_p50": round(statistics.median(latencies), 1),
        "retrieval_ms_p95": round(statistics.quantiles(latencies, n=20)[18], 1),
        "isolation_leaks": leaks,
        "overall": mean_scores(rows),
        "by_style": {k: {"n": len(v), **mean_scores(v)} for k, v in sorted(by_style.items())},
        "by_format": {k: {"n": len(v), **mean_scores(v)} for k, v in sorted(by_format.items())},
        "items": details,
    }


def markdown_row(r: dict[str, Any]) -> str:
    o = r["overall"]
    cells = [
        r["date"],
        f"{r['pipeline']}: {r['description']}",
        f"{o['recall@5']:.3f}",
        f"{o['precision@5']:.3f}",
        f"{o['mrr@10']:.3f}",
        f"{o['ndcg@10']:.3f}",
        f"{r['retrieval_ms_p50']}",
    ]
    return "| " + " | ".join(cells) + " |"


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--pipeline", choices=sorted(PIPELINES), default="baseline")
    p.add_argument("--embedder", default="BAAI/bge-m3")
    p.add_argument("--device", default="cuda")
    p.add_argument("--top-k", type=int, default=10)
    args = p.parse_args()

    report = evaluate(PIPELINES[args.pipeline], args)
    REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = REPORTS / f"retrieval_{args.pipeline}_{stamp}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"scored {report['items_scored']} of {report['items_total']} items")
    print(f"chunks {report['corpus']['chunks']}, no text: {report['corpus']['docs_without_text']}")
    print(f"isolation leaks: {report['isolation_leaks']}")
    for group in ("by_style", "by_format"):
        for k, v in report[group].items():
            print(
                f"  {group[3:]:6} {k:12} n={v['n']:3} recall@5={v['recall@5']:.3f} "
                f"mrr@10={v['mrr@10']:.3f}"
            )
    print(markdown_row(report))
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
