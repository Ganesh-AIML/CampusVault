"""Summarise one document, even one longer than the LLM's context (PRD F4), by map-reduce:
split its sections into parts that fit, take key-fact notes per part (map), then write a
5-point summary from the notes (reduce, streamed to the user). A one-part document skips the
map step. Only documents the caller may read are considered (global + their own private).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import prompts
from app.api.deps import AuthUser
from app.db.models import Document, Section
from app.services.kb import readable_documents

PART_CHARS = 9000  # ~2,300 tokens per map call, well inside an 8k context
WORD = re.compile(r"[a-z0-9]+")
FILLER = {
    "summarise",
    "summarize",
    "summary",
    "give",
    "me",
    "a",
    "an",
    "the",
    "of",
    "please",
    "document",
    "doc",
    "file",
    "pdf",
    "docx",
    "my",
    "our",
    "this",
    "that",
    "for",
    "on",
    "in",
}


def _words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if w not in FILLER}


async def find_document(
    db: AsyncSession, user: AuthUser, request: str, project_id: uuid.UUID | None = None
) -> tuple[Document | None, list[str]]:
    """Best match by shared words between the request and the file name (stem split on -_. ).
    Only documents the chat can read: global, the user's private KB and, inside a project, that
    project's files."""
    owner_rule = readable_documents(user.id, user.is_admin, project_id)
    docs = list(await db.scalars(select(Document).where(owner_rule, Document.status == "ready")))
    wanted = _words(request)
    best, best_score = None, 0.0
    for d in docs:
        name = _words(d.filename.rsplit(".", 1)[0])
        if not name:
            continue
        score = len(wanted & name) / len(name)  # share of the file name mentioned
        if score > best_score:
            best, best_score = d, score
    if best_score < 0.34:  # less than a third of the name: ask instead of guessing
        return None, sorted(d.filename for d in docs)
    return best, []


def split_parts(sections: list[tuple[str, str]], limit: int = PART_CHARS) -> list[str]:
    parts: list[str] = []
    current = ""
    for heading, text in sections:
        block = f"{heading}\n{text}".strip()
        if current and len(current) + len(block) + 2 > limit:
            parts.append(current)  # flush first, so parts keep the document's order
            current = ""
        while len(block) > limit:  # one very long section: cut it
            parts.append(block[:limit])
            block = block[limit:]
        current = f"{current}\n\n{block}" if current else block
    if current:
        parts.append(current)
    return parts


async def summarise_document(
    db: AsyncSession,
    llm: Any,
    doc: Document,
    stream: Callable[[list[Any]], Awaitable[str]],
) -> str:
    rows = await db.execute(
        select(Section.heading, Section.text)
        .where(Section.document_id == doc.id)
        .order_by(Section.position)
    )
    parts = split_parts([(r.heading, r.text) for r in rows])
    if not parts:
        return prompts.REFUSAL
    if len(parts) == 1:
        notes = parts[0]
    else:
        notes_list = []
        for i, part in enumerate(parts, start=1):
            reply = await llm.ainvoke(
                [
                    SystemMessage(prompts.MAP_SYSTEM),
                    HumanMessage(
                        prompts.MAP_USER.format(
                            title=doc.filename, part=i, parts=len(parts), text=part
                        )
                    ),
                ]
            )
            notes_list.append(str(reply.content).strip())
        notes = "\n".join(notes_list)
    return await stream(
        [
            SystemMessage(prompts.REDUCE_SYSTEM),
            HumanMessage(prompts.REDUCE_USER.format(title=doc.filename, notes=notes)),
        ]
    )
