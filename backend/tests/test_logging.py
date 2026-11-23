"""SECURITY.md I7: logs contain no document text, questions or answers."""

import io
import json
import logging

import pytest

from app.core.logging import (
    NOISY_URL_LOGGERS,
    ContentSafeJsonFormatter,
    configure_logging,
    get_logger,
    log_event,
)

SECRET = "SAMPLE-SECRET-ZEBRA-4471"  # stands in for private document content


@pytest.fixture
def captured():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(ContentSafeJsonFormatter())
    logger = get_logger("test")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    yield logger, stream
    logger.removeHandler(handler)


def lines(stream):
    return [json.loads(x) for x in stream.getvalue().splitlines()]


def test_safe_fields_are_logged(captured):
    logger, stream = captured
    log_event(logger, "chat.answered", user_id="u1", latency_ms=42, cache_hit=False)
    (rec,) = lines(stream)
    assert rec["event"] == "chat.answered"
    assert rec["user_id"] == "u1"
    assert rec["latency_ms"] == 42
    assert "dropped_fields" not in rec


def test_content_fields_are_dropped(captured):
    logger, stream = captured
    log_event(logger, "chat.answered", user_id="u1", question=SECRET, answer=SECRET, text=SECRET)
    out = stream.getvalue()
    assert SECRET not in out
    (rec,) = lines(stream)
    assert rec["dropped_fields"] == ["answer", "question", "text"]


def test_printf_args_are_not_interpolated_for_app_loggers(captured):
    logger, stream = captured
    logger.info("question was %s", SECRET)
    assert SECRET not in stream.getvalue()
    assert lines(stream)[0]["event"] == "question was %s"


def test_exception_messages_are_not_logged_outside_dev(captured):
    logger, stream = captured
    try:
        raise ValueError(f"bad chunk: {SECRET}")
    except ValueError:
        logger.exception("ingest.failed")
    assert SECRET not in stream.getvalue()
    assert lines(stream)[0]["error_type"] == "ValueError"


def test_url_logging_libraries_are_quietened():
    configure_logging("DEBUG")
    for name in NOISY_URL_LOGGERS:
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
