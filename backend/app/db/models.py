"""PostgreSQL schema (ARCHITECTURE.md section 6).

Scoping rule: every row that holds user data carries the owning `user_id` / `owner_id`, so each
query can filter on it. Global documents have `owner_id = NULL`. Short string columns with CHECK
constraints are used instead of PostgreSQL ENUM types, which are awkward to change in migrations.
query_log and web_search_audit never store chat text (web_search_audit stores only the scrubbed
query that actually left the machine).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

ROLES = ("admin", "faculty")
SCOPES = ("global", "private", "project")
DOC_STATUSES = ("queued", "processing", "ready", "failed")
MESSAGE_ROLES = ("user", "assistant")
WEB_SEARCH_MODES = ("ask", "always")
ROUTES = ("kb", "web", "refused", "smalltalk", "cache", "summarise")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _user_fk(nullable: bool = False) -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=nullable
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="role"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _created()


class UserSettings(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint(_in("web_search_mode", WEB_SEARCH_MODES), name="web_search_mode"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    web_search_mode: Mapped[str] = mapped_column(String(8), nullable=False, default="ask")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)


class Project(Base):
    """A faculty member's workspace: its own chats and files (ADR-025)."""

    __tablename__ = "projects"
    __table_args__ = (Index("ix_projects_owner_id_updated_at", "owner_id", "updated_at"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    owner_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


def _project_fk() -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_in("scope", SCOPES), name="scope"),
        CheckConstraint(_in("status", DOC_STATUSES), name="status"),
        CheckConstraint(
            "(scope = 'global' AND owner_id IS NULL AND project_id IS NULL) "
            "OR (scope = 'private' AND owner_id IS NOT NULL AND project_id IS NULL) "
            "OR (scope = 'project' AND owner_id IS NOT NULL AND project_id IS NOT NULL)",
            name="scope_owner",
        ),
        # the same file cannot be uploaded twice into one knowledge base
        # (owner NULL = global KB; project NULL = the owner's private KB)
        UniqueConstraint("owner_id", "project_id", "sha256", postgresql_nulls_not_distinct=True),
        Index("ix_documents_owner_id_created_at", "owner_id", "created_at"),
        Index("ix_documents_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    owner_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    project_id: Mapped[uuid.UUID | None] = _project_fk()
    scope: Mapped[str] = mapped_column(String(8), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)  # original, display only
    stored_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # uuid.ext
    mime: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pages: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    error: Mapped[str | None] = mapped_column(String(255))  # error code only, never content
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Section(Base):
    """Parent chunks: one per document section; child chunks in Chroma point here."""

    __tablename__ = "sections"
    __table_args__ = (Index("ix_sections_owner_id_document_id", "owner_id", "document_id"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    heading: Mapped[str] = mapped_column(Text, nullable=False, default="")
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, nullable=False)


class KbVersion(Base):
    """Bumped on every upload/delete; part of the answer-cache key, so stale answers expire."""

    __tablename__ = "kb_versions"

    # global | user:<id> | project:<id>
    scope_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Thread(Base):
    __tablename__ = "threads"
    __table_args__ = (
        Index("ix_threads_user_id_updated_at", "user_id", "updated_at"),
        Index("ix_threads_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    project_id: Mapped[uuid.UUID | None] = _project_fk()
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New chat")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(_in("role", MESSAGE_ROLES), name="role"),
        Index("ix_messages_thread_id_created_at", "thread_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    thread_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("threads.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sources: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    route: Mapped[str | None] = mapped_column(String(16))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class WebSearchAudit(Base):
    """What left the machine: the scrubbed query the user approved (or a refusal)."""

    __tablename__ = "web_search_audit"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = _user_fk()
    query_sent: Mapped[str | None] = mapped_column(String(500))
    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # approved | denied | auto
    created_at: Mapped[datetime] = _created()


class QueryLog(Base):
    """Per-request metrics without any text, for aggregate admin stats."""

    __tablename__ = "query_log"
    __table_args__ = (CheckConstraint(_in("route", ROUTES), name="route"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = _user_fk()
    route: Mapped[str] = mapped_column(String(16), nullable=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    answerable: Mapped[bool | None] = mapped_column(Boolean)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _created()
