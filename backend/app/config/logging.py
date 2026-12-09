"""Logging configuration with request-ID correlation and optional JSON output."""

import json
import logging
import logging.config
from contextvars import ContextVar
from datetime import UTC, datetime

from app.config.settings import LogFormat, LogLevel

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
"""ID of the HTTP request currently being handled; set by the request-ID middleware."""

_STANDARD_RECORD_ATTRIBUTES = frozenset(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__.keys() | {"message", "request_id"}
)


class RequestIdFilter(logging.Filter):
    """Attach the current request ID (or ``-``) to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get() or "-"
        return True


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects for log aggregation in production."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRIBUTES:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: LogLevel, log_format: LogFormat) -> None:
    """Configure the root logger to write to stdout in the selected format."""
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {"request_id": {"()": RequestIdFilter}},
            "formatters": {
                "text": {
                    "format": "%(asctime)s %(levelname)-8s [%(request_id)s] %(name)s: %(message)s",
                },
                "json": {"()": JsonFormatter},
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "formatter": log_format,
                    "filters": ["request_id"],
                },
            },
            "root": {"level": level, "handlers": ["console"]},
        }
    )
