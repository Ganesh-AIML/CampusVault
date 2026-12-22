"""Dense index: one Chroma collection per knowledge base (ADR-004).

`kb_global` for the global KB, `kb_user_<uuid hex>` for each faculty member's private KB and
`kb_project_<uuid hex>` for each project (see app/retrieval/scope.py), so a private chunk can
only be found by searching its own collection; there is no shared collection that a metadata
filter would have to protect. Embeddings are computed by us (BGE-M3),
not by Chroma. Telemetry is off: nothing about the data leaves the machine.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from app.retrieval.scope import GLOBAL_COLLECTION, KbScope

__all__ = ["GLOBAL_COLLECTION", "ChromaStore", "DenseHit", "collection_name"]


def collection_name(owner_id: uuid.UUID | None, project_id: uuid.UUID | None = None) -> str:
    return KbScope.of(owner_id, project_id).collection


@dataclass(frozen=True)
class DenseHit:
    id: str
    score: float  # cosine similarity, 1 = identical
    text: str
    metadata: dict[str, Any]


class ChromaStore:
    def __init__(self, url: str, database: str = "rag") -> None:
        import chromadb
        from chromadb.config import DEFAULT_TENANT
        from chromadb.config import Settings as ChromaSettings

        parsed = urlparse(url)
        conn = {
            "host": parsed.hostname or "127.0.0.1",
            "port": parsed.port or 8000,
            "ssl": parsed.scheme == "https",
            "settings": ChromaSettings(anonymized_telemetry=False),
        }
        admin = chromadb.AdminClient(
            ChromaSettings(
                chroma_api_impl="chromadb.api.fastapi.FastAPI",
                chroma_server_host=conn["host"],
                chroma_server_http_port=conn["port"],
                chroma_server_ssl_enabled=conn["ssl"],
                anonymized_telemetry=False,
            )
        )
        try:
            admin.get_database(database, tenant=DEFAULT_TENANT)
        except Exception:
            admin.create_database(database, tenant=DEFAULT_TENANT)
        self.client = chromadb.HttpClient(**conn, tenant=DEFAULT_TENANT, database=database)

    def _collection(self, name: str, create: bool) -> Any:
        if create:
            return self.client.get_or_create_collection(
                name, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
            )
        try:
            return self.client.get_collection(name, embedding_function=None)
        except Exception as exc:  # chromadb.errors.NotFoundError
            if type(exc).__name__ == "NotFoundError":
                return None
            raise

    def add(
        self,
        name: str,
        ids: list[str],
        embeddings: Any,
        texts: list[str],
        metadatas: list[dict[str, Any]],
        batch: int = 256,
    ) -> None:
        col = self._collection(name, create=True)
        clean = [{k: v for k, v in m.items() if v is not None} for m in metadatas]
        for i in range(0, len(ids), batch):
            col.add(
                ids=ids[i : i + batch],
                embeddings=[list(map(float, e)) for e in embeddings[i : i + batch]],
                documents=texts[i : i + batch],
                metadatas=clean[i : i + batch],
            )

    def delete_document(self, name: str, document_id: str) -> None:
        col = self._collection(name, create=False)
        if col is not None:
            col.delete(where={"document_id": document_id})

    def all_chunks(self, name: str) -> tuple[list[str], list[str]]:
        """(ids, texts) of every chunk in a collection, for rebuilding the BM25 index."""
        col = self._collection(name, create=False)
        if col is None:
            return [], []
        got = col.get(include=["documents"])
        return list(got["ids"]), list(got["documents"])

    def get(self, name: str, ids: list[str]) -> dict[str, tuple[str, dict[str, Any]]]:
        """{id: (text, metadata)} for the ids that exist in the collection."""
        col = self._collection(name, create=False)
        if col is None or not ids:
            return {}
        got = col.get(ids=ids, include=["documents", "metadatas"])
        return {
            i: (t, m or {})
            for i, t, m in zip(got["ids"], got["documents"], got["metadatas"], strict=True)
        }

    def count(self, name: str) -> int:
        col = self._collection(name, create=False)
        return 0 if col is None else col.count()

    def query(self, name: str, embedding: Any, k: int) -> list[DenseHit]:
        col = self._collection(name, create=False)
        if col is None:
            return []
        res = col.query(
            query_embeddings=[list(map(float, embedding))],
            n_results=k,
            include=["distances", "documents", "metadatas"],
        )
        return [
            DenseHit(id_, 1.0 - dist, text, meta or {})
            for id_, dist, text, meta in zip(
                res["ids"][0],
                res["distances"][0],
                res["documents"][0],
                res["metadatas"][0],
                strict=True,
            )
        ]

    def drop(self, name: str) -> None:
        if self._collection(name, create=False) is not None:
            self.client.delete_collection(name)

    def drop_all(self) -> None:
        """Delete every collection in this database (tests only)."""
        for col in self.client.list_collections():
            self.client.delete_collection(col.name)
