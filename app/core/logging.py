from __future__ import annotations

import logging
import sys
from contextvars import ContextVar

session_id_var: ContextVar[str] = ContextVar("session_id", default="-")
turn_id_var: ContextVar[str] = ContextVar("turn_id", default="-")

LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | "
    "session=%(session_id)s | turn=%(turn_id)s | op=%(operation)s | "
    "code=%(error_code)s | %(message)s"
)


class SessionContextFilter(logging.Filter):
    """Attach session, turn, operation, and error-code context to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.session_id = session_id_var.get()
        record.turn_id = turn_id_var.get()
        if not hasattr(record, "operation"):
            record.operation = "-"
        if not hasattr(record, "error_code"):
            record.error_code = "-"
        return True


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root application logging to stdout without duplicating handlers."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    handler: logging.Handler | None = next(
        (h for h in root_logger.handlers if getattr(h, "_app_log_handler", False)),
        None,
    )

    if handler is None:
        handler = logging.StreamHandler(sys.stdout)
        handler._app_log_handler = True  # type: ignore[attr-defined]
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handler.addFilter(SessionContextFilter())
        root_logger.addHandler(handler)

    handler.setLevel(level)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger instance."""
    return logging.getLogger(name)
