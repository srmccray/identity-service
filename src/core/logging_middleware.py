"""Request ID correlation middleware and structured JSON HTTP logging."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")

http_logger = logging.getLogger("core.http")


def get_request_id() -> str:
    """Return the active correlation request ID from context, if any."""
    return _request_id_ctx.get()


def resolve_request_id(candidate: str | None) -> str:
    """Validate an incoming X-Request-ID token or generate a fresh UUID4."""
    if candidate:
        stripped = candidate.strip()
        if _REQUEST_ID_PATTERN.fullmatch(stripped):
            return stripped
    return str(uuid.uuid4())


def format_access_log(
    *,
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
) -> str:
    """Serialize a structured JSON HTTP access log without headers or secrets."""
    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        "level": "INFO",
        "event": "http.request",
        "request_id": request_id,
        "method": method,
        "path": path,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 3),
    }
    return json.dumps(payload, sort_keys=True)


class RequestIDMiddleware:
    """ASGI middleware correlating X-Request-ID across state, logs, and responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        request_id = resolve_request_id(headers.get("x-request-id"))

        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        token = _request_id_ctx.set(request_id)

        status_code = 500
        start = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = (time.perf_counter() - start) * 1000.0
            http_logger.info(
                format_access_log(
                    request_id=request_id,
                    method=str(scope.get("method", "")),
                    path=str(scope.get("path", "/")),
                    status_code=status_code,
                    duration_ms=duration_ms,
                )
            )
            _request_id_ctx.reset(token)
