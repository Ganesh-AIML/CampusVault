"""Background worker (ARQ on Redis). Uploads return 202 at once; this process does the slow part.

Run, from backend/:   uv run arq app.worker.WorkerSettings

Status transitions: queued -> processing -> ready | failed. A failure stores only an error code,
never document text. One job at a time (max_jobs=1): ingestion will use the GPU embedder, and
the 6 GB card cannot hold two copies next to the LLM.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from arq.connections import RedisSettings

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger, log_event
from app.db.models import Document
from app.db.session import create_engine, create_sessionmaker
from app.ingestion.pipeline import IngestError, ingest_file
from app.services.kb import bump_kb_version, scope_key
from app.services.storage import file_path

log = get_logger("worker")


async def ingest_document(ctx: dict[str, Any], document_id: str) -> str:
    settings: Settings = ctx["settings"]
    async with ctx["sessionmaker"]() as db:
        doc = await db.get(Document, uuid.UUID(document_id))
        if doc is None:  # deleted before the job ran
            return "missing"
        doc.status, doc.error = "processing", None
        await db.commit()
        log_event(log, "ingest_started", document_id=document_id, scope=doc.scope)

        try:
            path = file_path(settings, doc.owner_id, doc.stored_name)
            result = await asyncio.to_thread(ingest_file, path, doc.mime)
        except IngestError as exc:
            doc.status, doc.error = "failed", exc.code
        except Exception as exc:  # unexpected: keep the worker alive, record only the type
            doc.status, doc.error = "failed", "internal_error"
            log_event(
                log,
                "ingest_crashed",
                level=40,
                document_id=document_id,
                error_type=type(exc).__name__,
            )
        else:
            doc.status, doc.pages, doc.chunk_count = "ready", result.pages, result.chunk_count
            await bump_kb_version(db, scope_key(doc.owner_id))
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


async def startup(ctx: dict[str, Any]) -> None:
    settings = ctx.get("settings") or get_settings()
    configure_logging(settings.log_level, settings.app_env)
    ctx["settings"] = settings
    ctx["engine"] = create_engine(settings)
    ctx["sessionmaker"] = create_sessionmaker(ctx["engine"])


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["engine"].dispose()


class WorkerSettings:
    functions = [ingest_document]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 1
    job_timeout = 15 * 60
    max_tries = 2
