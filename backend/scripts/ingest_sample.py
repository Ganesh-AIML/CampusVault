"""Ingest the rendered sample corpus (data/sample_corpus) into the running stack, through the
same upload validation and worker job the API uses: global documents as the admin's global KB,
private documents into their fictional owner's private KB.

Needs: docker compose up -d, migrations applied, corpus rendered
(uv run python -m scripts.generate_sample_docs). Seeds the users if missing. Safe to re-run:
files already in a knowledge base are skipped (same SHA-256).

Usage, from backend/:
    uv run python -m scripts.ingest_sample
    uv run python -m scripts.ingest_sample --device cuda    # faster; stop the API first (VRAM)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import User
from app.services.documents import create_document
from app.worker import ingest_document, shutdown, startup
from scripts.seed_users import SEED_USERS, seed

CORPUS = Path(__file__).resolve().parents[2] / "data" / "sample_corpus"


class _NoQueue:
    """Collects job ids instead of sending them to Redis; this script runs them inline."""

    def __init__(self) -> None:
        self.ids: list[str] = []

    async def enqueue_job(self, _name: str, document_id: str, **_: Any) -> None:
        self.ids.append(document_id)


async def run(device: str | None) -> int:
    settings = get_settings()
    if device:
        settings = settings.model_copy(update={"ingest_device": device})
    manifest = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))

    ctx: dict[str, Any] = {"settings": settings}
    await startup(ctx)
    try:
        for email, note in await seed(ctx["engine"]):
            if note != "exists":
                print(f"created {email:28} {note}")  # dev-only seed password, shown once
        async with ctx["sessionmaker"]() as db:
            owners = {
                su.corpus_owner: (await db.scalar(select(User.id).where(User.email == su.email)))
                for su in SEED_USERS
                if su.corpus_owner
            }
        queue = _NoQueue()
        skipped = 0
        for entry in manifest:
            owner_id: uuid.UUID | None = owners[entry["owner"]] if entry["owner"] else None
            path = CORPUS / entry["path"]
            async with ctx["sessionmaker"]() as db:
                with path.open("rb") as f:
                    upload = UploadFile(file=f, filename=path.name)
                    try:
                        await create_document(db, queue, settings, upload, owner_id)
                    except ApiError as exc:
                        if exc.code != "duplicate":
                            raise
                        skipped += 1
        where = device or settings.ingest_device
        print(f"queued {len(queue.ids)}, already present {skipped}; ingesting on {where}")
        failed = 0
        for n, doc_id in enumerate(queue.ids, start=1):
            t = time.perf_counter()
            status = await ingest_document(ctx, doc_id)
            failed += status != "ready"
            print(f"  [{n}/{len(queue.ids)}] {doc_id} {status} ({time.perf_counter() - t:.1f}s)")
        return 1 if failed else 0
    finally:
        await shutdown(ctx)


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--device", choices=["cpu", "cuda"], help="override INGEST_DEVICE")
    return asyncio.run(run(p.parse_args().device))


if __name__ == "__main__":
    raise SystemExit(main())
