"""ASGI request size limit middleware."""

from __future__ import annotations

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import error_envelope


class RequestSizeLimitMiddleware:
    """Reject HTTP requests whose body exceeds ``max_bytes`` with 413 payload_too_large."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    def _payload_too_large_response(self) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content=error_envelope(
                "payload_too_large",
                f"Request body exceeds {self.max_bytes} bytes.",
                {"maxBytes": self.max_bytes},
            ),
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        has_content_length = False
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    content_length = int(value.decode("latin-1").strip())
                except ValueError:
                    break
                has_content_length = True
                if content_length > self.max_bytes:
                    response = self._payload_too_large_response()
                    await response(scope, receive, send)
                    return
                break

        if has_content_length:
            await self.app(scope, receive, send)
            return

        # For chunked/unknown-length requests, read up to max_bytes + 1 before invoking the app
        # so FastAPI's body-parsing error handler cannot mask a 413 as 400.
        buffered_messages: list[Message] = []
        total_bytes = 0
        while True:
            message = await receive()
            if message["type"] == "http.request":
                total_bytes += len(message.get("body", b""))
                if total_bytes > self.max_bytes:
                    response = self._payload_too_large_response()
                    await response(scope, receive, send)
                    return
                buffered_messages.append(message)
                if not message.get("more_body", False):
                    break
            else:
                buffered_messages.append(message)
                break

        index = 0

        async def replay_receive() -> Message:
            nonlocal index
            if index < len(buffered_messages):
                msg = buffered_messages[index]
                index += 1
                return msg
            return await receive()

        await self.app(scope, replay_receive, send)
