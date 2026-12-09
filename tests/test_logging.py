"""Tests for log formatting and request-ID correlation."""

import json
import logging

from app.config.logging import JsonFormatter, RequestIdFilter, request_id_var


def make_record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_produces_valid_json_with_request_id() -> None:
    token = request_id_var.set("req-123")
    try:
        record = make_record("hello", http_status=200)
        RequestIdFilter().filter(record)
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)

    assert payload["message"] == "hello"
    assert payload["level"] == "INFO"
    assert payload["request_id"] == "req-123"
    assert payload["http_status"] == 200


def test_json_formatter_keeps_georgian_text_readable() -> None:
    record = make_record("გამარჯობა")
    RequestIdFilter().filter(record)

    assert "გამარჯობა" in JsonFormatter().format(record)


def test_request_id_defaults_to_dash_outside_requests() -> None:
    record = make_record("background task")
    RequestIdFilter().filter(record)

    assert record.__dict__["request_id"] == "-"
