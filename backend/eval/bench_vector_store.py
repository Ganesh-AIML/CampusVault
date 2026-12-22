"""FAISS vs Chroma for the dense search step (EVALUATION.md, Vector store).

Uses the real BGE-M3 vectors already stored in Chroma by ingestion (every collection of the dev
database: kb_global and kb_user_<id>) and the golden questions as queries. Each query searches
the global collection and the asking user's private one, top 20 each, as the retriever does.

Compared:
  chroma        the deployed Chroma 1.5.9 server (HNSW, cosine), queried over HTTP
  faiss_flat    FAISS IndexFlatIP, exact inner product on normalised vectors, in-process
  faiss_hnsw    FAISS IndexHNSWFlat (M=32, efConstruction 200, efSearch 64), in-process

Reported per system: query p50 / p95 (ms, both scopes of one question), recall@20 against the
exact FAISS result, and index size (FAISS: serialised index bytes; Chroma: its /data directory
on the container, which also holds documents, metadata and the test database).

--scale N adds N synthetic vectors to the global scope (real vectors plus Gaussian noise,
re-normalised) in a temporary Chroma collection and in FAISS, to see how both behave beyond the
sample corpus size. The temporary collection is deleted afterwards.

Usage, from backend/ (stack up, corpus ingested):
    uv run python -m eval.bench_vector_store [--scale 50000]
Writes eval/reports/vector_store_<UTC timestamp>.json and prints Markdown rows.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from typing import Any

import numpy as np

from eval.live_chat import percentiles
from eval.run_retrieval import REPORTS, load_golden

K = 20
SCALE_COLLECTION = "bench_scale_tmp"


def chroma_client() -> Any:
    from app.core.config import get_settings
    from app.retrieval.stores.chroma_store import ChromaStore

    s = get_settings()
    return ChromaStore(s.chroma_url, s.chroma_database).client


def load_vectors(client: Any) -> dict[str, tuple[list[str], np.ndarray]]:
    out = {}
    for col in client.list_collections():
        name = col if isinstance(col, str) else col.name
        if not name.startswith("kb_"):
            continue
        got = client.get_collection(name).get(include=["embeddings"])
        out[name] = (got["ids"], np.asarray(got["embeddings"], dtype=np.float32))
    return out


def faiss_indexes(vectors: dict[str, tuple[list[str], np.ndarray]]) -> dict[str, dict[str, Any]]:
    import faiss

    flat, hnsw = {}, {}
    for name, (_, x) in vectors.items():
        f = faiss.IndexFlatIP(x.shape[1])
        f.add(x)
        flat[name] = f
        h = faiss.IndexHNSWFlat(x.shape[1], 32, faiss.METRIC_INNER_PRODUCT)
        h.hnsw.efConstruction = 200
        h.add(x)
        h.hnsw.efSearch = 64
        hnsw[name] = h
    return {"faiss_flat": flat, "faiss_hnsw": hnsw}


def faiss_bytes(indexes: dict[str, Any]) -> int:
    import faiss

    return sum(int(faiss.serialize_index(i).nbytes) for i in indexes.values())


def chroma_data_bytes() -> int | None:
    try:
        out = subprocess.run(
            ["docker", "compose", "exec", "-T", "chroma", "du", "-sb", "/data"],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        return int(out.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def scopes_for(user: str, user_collections: dict[str, str], global_name: str) -> list[str]:
    own = user_collections.get(user)
    return [global_name, own] if own else [global_name]


def run_system(
    search: Any, queries: list[tuple[np.ndarray, list[str]]]
) -> tuple[list[float], list[set[str]]]:
    times, results = [], []
    for q, scopes in queries:
        t = time.perf_counter()
        found: set[str] = set()
        for s in scopes:
            found |= search(s, q)
        times.append((time.perf_counter() - t) * 1000)
        results.append(found)
    return times, results


def bench(args: argparse.Namespace) -> dict[str, Any]:
    from sqlalchemy import create_engine as sync_engine
    from sqlalchemy import text

    from app.core.config import get_settings
    from app.ml import registry
    from app.retrieval.stores.chroma_store import collection_name
    from scripts.seed_users import SEED_USERS

    settings = get_settings()
    client = chroma_client()
    vectors = load_vectors(client)
    global_name = collection_name(None)

    # map golden users to their private collection
    url = settings.database_url.get_secret_value().replace("+asyncpg", "+psycopg")
    eng = sync_engine(url)
    user_collections = {}
    with eng.connect() as c:
        for su in SEED_USERS:
            uid = c.execute(text("select id from users where email = :e"), {"e": su.email}).scalar()
            if uid is not None and su.corpus_owner:
                user_collections[su.corpus_owner] = collection_name(uid)
    eng.dispose()

    ids_of = {name: ids for name, (ids, _) in vectors.items()}
    if args.scale:
        rng = np.random.default_rng(0)
        base = vectors[global_name][1]
        extra = base[rng.integers(0, len(base), args.scale)] + rng.normal(
            0, args.noise, (args.scale, base.shape[1])
        ).astype(np.float32)
        extra /= np.linalg.norm(extra, axis=1, keepdims=True)
        x = np.vstack([base, extra]).astype(np.float32)
        ids = [*ids_of[global_name], *(f"synthetic-{i}" for i in range(args.scale))]
        tmp = client.get_or_create_collection(
            SCALE_COLLECTION, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
        )
        for s in range(0, len(ids), 4000):
            tmp.add(ids=ids[s : s + 4000], embeddings=x[s : s + 4000].tolist())
        vectors = {SCALE_COLLECTION: (ids, x)}
        ids_of = {SCALE_COLLECTION: ids}
        global_name, user_collections = SCALE_COLLECTION, {}

    golden = load_golden()
    device = registry.resolve_device(args.device)
    q_vecs = registry.embed([g["question"] for g in golden], settings.embedding_model, device)
    queries = [
        (np.asarray(v, dtype=np.float32), scopes_for(g["user"], user_collections, global_name))
        for v, g in zip(q_vecs, golden, strict=True)
    ]

    t = time.perf_counter()
    idx = faiss_indexes(vectors)
    faiss_build_s = round(time.perf_counter() - t, 2)
    cols = {name: client.get_collection(name) for name in vectors}

    def chroma_search(scope: str, q: np.ndarray) -> set[str]:
        r = cols[scope].query(query_embeddings=[q.tolist()], n_results=K, include=[])
        return set(r["ids"][0])

    def faiss_search(kind: str) -> Any:
        def search(scope: str, q: np.ndarray) -> set[str]:
            _, found = idx[kind][scope].search(q[None, :], K)
            return {ids_of[scope][i] for i in found[0] if i >= 0}

        return search

    systems = {
        "chroma": chroma_search,
        "faiss_flat": faiss_search("faiss_flat"),
        "faiss_hnsw": faiss_search("faiss_hnsw"),
    }
    for search in systems.values():  # warm-up: connections, caches
        run_system(search, queries[:5])
    results = {}
    exact = None
    for name in ("faiss_flat", "chroma", "faiss_hnsw"):
        times, found = run_system(systems[name], queries)
        if name == "faiss_flat":
            exact = found
        recall = [len(f & e) / max(len(e), 1) for f, e in zip(found, exact, strict=True)]
        results[name] = {
            **percentiles(times),
            "recall@20_vs_exact": round(float(np.mean(recall)), 4),
        }
    results["faiss_flat"]["index_bytes"] = faiss_bytes(idx["faiss_flat"])
    results["faiss_hnsw"]["index_bytes"] = faiss_bytes(idx["faiss_hnsw"])
    results["chroma"]["index_bytes"] = chroma_data_bytes()

    if args.scale:
        client.delete_collection(SCALE_COLLECTION)

    return {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "vectors": {name: len(ids) for name, ids in ids_of.items()},
        "dim": int(next(iter(vectors.values()))[1].shape[1]),
        "queries": len(queries),
        "k": K,
        "scale": args.scale,
        "noise": args.noise if args.scale else None,
        "faiss_build_s": faiss_build_s,
        "results": results,
    }


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--scale", type=int, default=0, help="synthetic vectors to add (0 = none)")
    p.add_argument("--noise", type=float, default=0.02, help="noise std for synthetic vectors")
    p.add_argument("--device", default="cpu", help="device for embedding the questions")
    args = p.parse_args()

    report = bench(args)
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"vector_store_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    total = sum(report["vectors"].values())
    print(json.dumps(report, indent=2))
    for name, r in report["results"].items():
        size = r["index_bytes"]
        size_s = f"{size / 1e6:.1f} MB" if size else "n/a"
        print(
            f"| {report['date']} | {name} ({total} vectors, recall@20 vs exact "
            f"{r['recall@20_vs_exact']}) | {size_s} | {r['p50']} | {r['p95']} |"
        )
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
