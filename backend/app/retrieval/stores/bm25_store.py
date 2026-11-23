"""Keyword index: one bm25s index per knowledge base, stored as files (ADR-011).

Only the ingestion worker writes. A rebuild goes to a fresh folder and is swapped in with a
rename, so a reader never sees half an index. Readers load the whole index into memory (no
memory map, so no open file handles on Windows) and reload when the KB version changes.
Words are lower-cased, English stop words removed and stemmed ("attending" ~ "attendance").
"""

from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

IDS_FILE = "chunk_ids.json"


@lru_cache(maxsize=1)
def _stemmer() -> Any:
    import Stemmer

    return Stemmer.Stemmer("english")


def _tokenize(texts: list[str]) -> Any:
    import bm25s

    return bm25s.tokenize(texts, stopwords="en", stemmer=_stemmer(), show_progress=False)


def index_dir(root: Path, collection: str) -> Path:
    return root / collection


@dataclass(frozen=True)
class SparseHit:
    id: str
    score: float


def rebuild(root: Path, collection: str, ids: list[str], texts: list[str]) -> None:
    """Replace the collection's index with one built from (ids, texts); remove it if empty."""
    import bm25s

    final = index_dir(root, collection)
    root.mkdir(parents=True, exist_ok=True)
    if not ids:
        shutil.rmtree(final, ignore_errors=True)
        return
    tmp = root / f".{collection}.{uuid.uuid4().hex}.tmp"
    retriever = bm25s.BM25()
    retriever.index(_tokenize(texts), show_progress=False)
    retriever.save(str(tmp), show_progress=False)
    (tmp / IDS_FILE).write_text(json.dumps(ids), encoding="utf-8")
    old = root / f".{collection}.{uuid.uuid4().hex}.old"
    if final.exists():
        final.rename(old)
    tmp.rename(final)
    shutil.rmtree(old, ignore_errors=True)


class Bm25Index:
    def __init__(self, retriever: Any, ids: list[str]) -> None:
        self.retriever = retriever
        self.ids = ids

    @classmethod
    def load(cls, root: Path, collection: str) -> Bm25Index | None:
        import bm25s

        folder = index_dir(root, collection)
        if not (folder / IDS_FILE).exists():
            return None
        ids = json.loads((folder / IDS_FILE).read_text(encoding="utf-8"))
        return cls(bm25s.BM25.load(str(folder), mmap=False), ids)

    def search(self, query: str, k: int) -> list[SparseHit]:
        k = min(k, len(self.ids))
        if k == 0:
            return []
        docs, scores = self.retriever.retrieve(_tokenize([query]), k=k, show_progress=False)
        return [
            SparseHit(self.ids[int(d)], float(s))
            for d, s in zip(docs[0], scores[0], strict=True)
            if s > 0
        ]
