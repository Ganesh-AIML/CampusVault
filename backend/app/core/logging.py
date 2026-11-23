"""Structured JSON logging that never records content (SECURITY.md, invariant I7).

Logs may hold ids, counts, timings, labels and status codes. Never questions, answers,
document text, prompts or web queries. Enforced in code, not just by convention:

1. `log_event()` keeps only fields whose *names* are in SAFE_FIELDS. Other fields are
   dropped; only their names are recorded, so a mistake is visible but nothing leaks.
2. For our own loggers ("app.*"), %-style args are never interpolated, so
   `log.info("q=%s", question)` logs the template "q=%s", not the question.
3. Third-party loggers that print full URLs (httpx would print SearXNG `?q=...`)
   are raised to WARNING.
4. Outside dev, exceptions are logged by type only (messages can quote content).
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

APP_LOGGER_PREFIX = "app"

# Field names that are safe by construction: identifiers, numbers, short labels.
SAFE_FIELDS = frozenset(
    {
        "user_id",
        "thread_id",
        "message_id",
        "document_id",
        "request_id",
        "job_id",
        "scope",
        "role",
        "route",
        "status",
        "status_code",
        "method",
        "path",
        "model",
        "provider",
        "count",
        "chunk_count",
        "page_count",
        "size_bytes",
        "latency_ms",
        "duration_ms",
        "cache_hit",
        "answerable",
        "decision",
        "error_type",
        "error_code",
        "kb_version",
        "attempt",
    }
)

# Loggers that would otherwise print request URLs (and therefore search queries) at INFO.
NOISY_URL_LOGGERS = ("httpx", "httpx2", "httpcore")


def get_logger(name: str) -> logging.Logger:
    """Logger under the 'app' namespace, e.g. get_logger("ingestion")."""
    return logging.getLogger(f"{APP_LOGGER_PREFIX}.{name}")


def log_event(logger: logging.Logger, event: str, level: int = logging.INFO, **fields: Any) -> None:
    """Log an event name plus allowlisted fields. Unknown field names are dropped."""
    safe = {k: v for k, v in fields.items() if k in SAFE_FIELDS}
    dropped = sorted(set(fields) - SAFE_FIELDS)
    if dropped:
        safe["dropped_fields"] = dropped
    logger.log(level, event, extra={"fields": safe})


class ContentSafeJsonFormatter(logging.Formatter):
    def __init__(self, include_tracebacks: bool = False) -> None:
        super().__init__()
        self.include_tracebacks = include_tracebacks

    def format(self, record: logging.LogRecord) -> str:
        is_app = record.name == APP_LOGGER_PREFIX or record.name.startswith(APP_LOGGER_PREFIX + ".")
        # App loggers: template only, %-args are never interpolated.
        event = str(record.msg) if is_app and record.args else record.getMessage()

        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info and record.exc_info[0] is not None:
            payload["error_type"] = record.exc_info[0].__name__
            if self.include_tracebacks:
                payload["traceback"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO", app_env: str = "dev") -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(ContentSafeJsonFormatter(include_tracebacks=app_env == "dev"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in NOISY_URL_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
