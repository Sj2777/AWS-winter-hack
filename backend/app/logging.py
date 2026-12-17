"""Privacy-safe structured JSON logging and request logging middleware."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_EVENT_PATH_RE = re.compile(r"^/api/v1/events/([a-z]{1,3}_[A-Za-z0-9]{6,32})(?:/|$)")
_STRUCTURED_FIELDS = (
    "request_id",
    "method",
    "path",
    "status_code",
    "duration_ms",
    "user_id",
    "event_id",
)


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON without PII or secrets."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _STRUCTURED_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging() -> logging.Logger:
    """Configure and return the application request logger."""
    logger = logging.getLogger("shaadi.api")
    logger.setLevel(logging.INFO)
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    return logger


def _header_value(scope: Scope, target: bytes) -> str | None:
    for name, value in scope.get("headers", []):
        if name.lower() == target:
            decoded = value.decode("latin-1").strip()
            if decoded:
                return decoded
    return None


def _extract_event_id(scope: Scope) -> str | None:
    path_params = scope.get("path_params")
    if isinstance(path_params, dict):
        event_id = path_params.get("event_id")
        if isinstance(event_id, str) and event_id:
            return event_id
    match = _EVENT_PATH_RE.match(scope.get("path", ""))
    return match.group(1) if match else None


class RequestLoggingMiddleware:
    """ASGI middleware that emits one structured JSON log per HTTP request."""

    def __init__(self, app: ASGIApp, logger: logging.Logger | None = None) -> None:
        self.app = app
        self.logger = logger if logger is not None else configure_logging()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = (
            _header_value(scope, b"x-request-id")
            or _header_value(scope, b"x-amzn-trace-id")
            or str(uuid.uuid4())
        )
        start = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers", []))
                if not any(name.lower() == b"x-request-id" for name, _ in headers):
                    headers.append((b"x-request-id", request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            state = scope.get("state")
            user_id = state.get("user_id") if isinstance(state, dict) else None
            extra = {
                "request_id": request_id,
                "method": scope.get("method", ""),
                "path": scope.get("path", ""),
                "status_code": status_code,
                "duration_ms": duration_ms,
                "user_id": user_id,
                "event_id": _extract_event_id(scope),
            }
            if status_code >= 500:
                self.logger.error("request_failed", extra=extra)
            else:
                self.logger.info("request_completed", extra=extra)
