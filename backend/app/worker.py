"""Background worker (ARQ on Redis). Uploads return 202 at once; this process does the slow part.

Run, from backend/:   uv run arq app.worker.WorkerSettings

Jobs:
- ingest_document: queued -> processing -> ready | failed. Parse (OCR if needed), chunk, embed
  on the CPU (ADR-021), write sections + Chroma + BM25, bump the KB version.
- purge_document: remove a deleted document's chunks from Chroma and BM25.
- purge_project: drop a deleted project's whole Chroma collection and BM25 index.
The worker is the only writer of the indexes. One job at a time (max_jobs=1). A failure stores
only an error code, never document text.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import delete

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger, log_event
from app.db.models import Document
from app.db.models import Section as SectionRow
from app.db.session import create_engine, create_sessionmaker
from app.ingestion.pipeline import (
    IngestError,
    drop_scope,
    parse_document,
    remove_from_indexes,
    write_indexes,
)
from app.ml import registry
from app.retrieval.stores.chroma_store import ChromaStore
from app.services.kb import bump_kb_version, scope_key
from app.services.storage import file_path

log = get_logger("worker")


async def ingest_document(ctx: dict[str, Any], document_id: str) -> str:
    settings: Settings = ctx["settings"]
    chroma: ChromaStore = ctx["chroma"]
    async with ctx["sessionmaker"]() as db:
        doc = await db.get(Document, uuid.UUID(document_id))
        if doc is None:  # deleted before the job ran
            return "missing"
        doc.status, doc.error = "processing", None
        await db.commit()
        log_event(log, "ingest_started", document_id=document_id, scope=doc.scope)

        indexed = False
        try:
            path = file_path(settings, doc.owner_id, doc.stored_name, doc.project_id)
            parsed = await asyncio.to_thread(
                parse_document, path, doc.mime, ctx["count_tokens"], settings
            )
            vectors = await asyncio.to_thread(ctx["embed"], [c.text for c in parsed.children])

            await db.execute(delete(SectionRow).where(SectionRow.document_id == doc.id))
            rows = [
                SectionRow(
                    document_id=doc.id,
                    owner_id=doc.owner_id,
                    position=s.position,
                    heading=s.path_text,
                    page_start=s.page_start,
                    page_end=s.page_end,
                    text=s.text,
                )
                for s in parsed.sections
            ]
            db.add_all(rows)
            await db.flush()  # assigns section ids
            section_ids = [r.id for r in rows]
            indexed = True
            await asyncio.to_thread(
                write_indexes,
                chroma,
                settings.bm25_dir,
                doc.owner_id,
                doc.id,
                parsed,
                section_ids,
                vectors,
                doc.project_id,
            )
        except Exception as exc:
            await db.rollback()
            doc = await db.get(Document, uuid.UUID(document_id))
            if doc is None:
                return "missing"
            doc.status = "failed"
            doc.error = exc.code if isinstance(exc, IngestError) else "internal_error"
            if not isinstance(exc, IngestError):
                log_event(
                    log,
                    "ingest_crashed",
                    level=40,
                    document_id=document_id,
                    error_type=type(exc).__name__,
                )
            if indexed:  # undo a partial index write
                await asyncio.to_thread(
                    remove_from_indexes,
                    chroma,
                    settings.bm25_dir,
                    doc.owner_id,
                    doc.id,
                    doc.project_id,
                )
        else:
            doc.status, doc.error = "ready", None
            doc.pages = parsed.pages if parsed.pages is not None else doc.pages
            doc.chunk_count = len(parsed.children)
            await bump_kb_version(db, scope_key(doc.owner_id, doc.project_id))
        await db.commit()
        log_event(
            log,
            "ingest_finished",
            document_id=document_id,
            status=doc.status,
            error_code=doc.error,
            chunk_count=doc.chunk_count,
        )
        return doc.status


async def purge_document(
    ctx: dict[str, Any], owner_id: str | None, document_id: str, project_id: str | None = None
) -> str:
    settings: Settings = ctx["settings"]
    owner = uuid.UUID(owner_id) if owner_id else None
    project = uuid.UUID(project_id) if project_id else None
    await asyncio.to_thread(
        remove_from_indexes,
        ctx["chroma"],
        settings.bm25_dir,
        owner,
        uuid.UUID(document_id),
        project,
    )
    log_event(log, "purge_finished", document_id=document_id)
    return "purged"


async def purge_project(ctx: dict[str, Any], project_id: str) -> str:
    settings: Settings = ctx["settings"]
    await asyncio.to_thread(drop_scope, ctx["chroma"], settings.bm25_dir, uuid.UUID(project_id))
    log_event(log, "project_purged", project_id=project_id)
    return "purged"


async def startup(ctx: dict[str, Any]) -> None:
    settings = ctx.get("settings") or get_settings()
    configure_logging(settings.log_level, settings.app_env)
    ctx["settings"] = settings
    ctx["engine"] = create_engine(settings)
    ctx["sessionmaker"] = create_sessionmaker(ctx["engine"])
    if "chroma" not in ctx:
        ctx["chroma"] = ChromaStore(settings.chroma_url, settings.chroma_database)
    if "embed" not in ctx:  # tests inject a small fake instead of the 2 GB model
        device = registry.resolve_device(settings.ingest_device)

        def embed(texts: list[str]) -> Any:
            return registry.embed(texts, settings.embedding_model, device)

        ctx["embed"] = embed
    if "count_tokens" not in ctx:
        ctx["count_tokens"] = registry.token_counter(settings.embedding_model)


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["engine"].dispose()


class WorkerSettings:
    functions = [ingest_document, purge_document, purge_project]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 1
    job_timeout = 15 * 60
    max_tries = 2
