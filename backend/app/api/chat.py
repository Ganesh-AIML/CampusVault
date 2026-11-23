"""Threads and chat (API.md, Chat). Answers stream as Server-Sent Events:
route -> token* -> sources -> done (or error). Faculty only; every thread query filters on the
caller's id, so another user's thread is "not found".
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.agent.graph import new_turn
from app.agent.runtime import get_runtime
from app.api.deps import DbSession, FacultyUser
from app.core.errors import ApiError, not_found
from app.core.logging import get_logger, log_event
from app.db.models import Message, QueryLog, Thread

router = APIRouter(tags=["chat"])
log = get_logger("chat")
LOG_ROUTE = {"question": "kb", "cache": "cache", "refused": "refused", "summarise": "summarise"}


class ThreadIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ThreadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: str
    content: str
    sources: list[dict[str, Any]]
    route: str | None
    created_at: datetime


async def owned_thread(db: DbSession, user_id: uuid.UUID, thread_id: uuid.UUID) -> Thread:
    thread = await db.scalar(
        select(Thread).where(Thread.id == thread_id, Thread.user_id == user_id)
    )
    if thread is None:
        raise not_found("thread")
    return thread


@router.get("/threads")
async def list_threads(user: FacultyUser, db: DbSession) -> list[ThreadOut]:
    rows = await db.scalars(
        select(Thread).where(Thread.user_id == user.id).order_by(Thread.updated_at.desc())
    )
    return [ThreadOut.model_validate(t) for t in rows]


@router.post("/threads", status_code=201)
async def create_thread(user: FacultyUser, body: ThreadIn, db: DbSession) -> ThreadOut:
    thread = Thread(user_id=user.id, title=(body.title or "New chat").strip() or "New chat")
    db.add(thread)
    await db.commit()
    await db.refresh(thread)
    return ThreadOut.model_validate(thread)


@router.get("/threads/{thread_id}/messages")
async def list_messages(user: FacultyUser, thread_id: uuid.UUID, db: DbSession) -> list[MessageOut]:
    await owned_thread(db, user.id, thread_id)
    rows = await db.scalars(
        select(Message).where(Message.thread_id == thread_id).order_by(Message.created_at)
    )
    return [MessageOut.model_validate(m) for m in rows]


@router.delete("/threads/{thread_id}", status_code=204)
async def delete_thread(
    user: FacultyUser, thread_id: uuid.UUID, db: DbSession, request: Request
) -> Response:
    thread = await owned_thread(db, user.id, thread_id)
    await db.delete(thread)  # messages cascade
    await db.commit()
    runtime = await get_runtime(request.app)
    await runtime.checkpointer.adelete_thread(str(thread_id))
    return Response(status_code=204)


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/threads/{thread_id}/messages")
async def post_message(
    user: FacultyUser, thread_id: uuid.UUID, body: MessageIn, db: DbSession, request: Request
) -> StreamingResponse:
    thread = await owned_thread(db, user.id, thread_id)
    locks: dict[uuid.UUID, asyncio.Lock] = request.app.state.thread_locks
    lock = locks.setdefault(thread_id, asyncio.Lock())
    if lock.locked():
        raise ApiError(409, "thread_busy", "Wait for the current answer to finish")
    question = body.content.strip()
    db.add(Message(thread_id=thread.id, role="user", content=question, sources=[]))
    if thread.title == "New chat":
        thread.title = question[:60] + ("..." if len(question) > 60 else "")
    await db.commit()
    runtime = await get_runtime(request.app)
    sessions = request.app.state.sessionmaker

    async def events() -> AsyncIterator[str]:
        async with lock:
            started = time.perf_counter()
            config = {
                "configurable": {
                    "thread_id": str(thread_id),
                    "user_id": str(user.id),
                    "role": user.role,
                }
            }
            final: dict[str, Any] = {}
            try:
                async for mode, chunk in runtime.graph.astream(
                    new_turn(question), config, stream_mode=["custom", "values"]
                ):
                    if mode == "values":
                        final = chunk
                        continue
                    kind = chunk.get("type")
                    if kind == "token":
                        yield sse("token", {"text": chunk["text"]})
                    elif kind == "route":
                        yield sse("route", {"route": chunk["route"]})
                    elif kind == "sources":
                        yield sse("sources", chunk["sources"])
            except Exception as exc:
                log_event(
                    log,
                    "chat_failed",
                    level=40,
                    thread_id=str(thread_id),
                    error_type=type(exc).__name__,
                )
                yield sse(
                    "error",
                    {
                        "code": "internal_error",
                        "message": "Something went wrong. Please try again.",
                    },
                )
                return

            latency_ms = round((time.perf_counter() - started) * 1000)
            route = final.get("route") or "question"
            async with sessions() as s:
                msg = Message(
                    thread_id=thread_id,
                    role="assistant",
                    content=final.get("answer", ""),
                    sources=final.get("sources", []),
                    route=route,
                    latency_ms=latency_ms,
                )
                s.add(msg)
                gate = final.get("gate") or {}
                s.add(
                    QueryLog(
                        user_id=user.id,
                        route=LOG_ROUTE.get(route, "kb"),
                        cache_hit=bool(final.get("cache_hit")),
                        answerable=gate.get("answerable"),
                        latency_ms=latency_ms,
                    )
                )
                t = await s.get(Thread, thread_id)
                if t is not None:
                    t.updated_at = datetime.now(t.updated_at.tzinfo)
                await s.commit()
                message_id = str(msg.id)
            log_event(
                log,
                "chat_answered",
                thread_id=str(thread_id),
                route=route,
                cache_hit=bool(final.get("cache_hit")),
                latency_ms=latency_ms,
            )
            yield sse(
                "done",
                {
                    "message_id": message_id,
                    "latency_ms": latency_ms,
                    "cache_hit": bool(final.get("cache_hit")),
                },
            )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
