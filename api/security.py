"""HTTP hardening for the LangLab API.

Single-process, in-memory controls are explicit v0.1 limits: production must
move rate limiting to the reverse proxy or a shared store (see
docs/architecture/security-architecture.md).
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from collections import defaultdict, deque
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .settings import Settings

logger = logging.getLogger("langlab.api")

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def error_body(code: str, message: str, request_id: str, details: object | None = None) -> dict:
    body: dict = {"error": {"code": code, "message": message, "request_id": request_id}}
    if details is not None:
        body["error"]["details"] = details
    return body


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


class RateLimiter:
    """Sliding-window limiter keyed by client address.

    Not shared across processes and reset on restart; acceptable for v0.1 and
    documented as such.
    """

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = max(limit, 1)
        self.window = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            if len(self._events) > 10_000:
                self._events.clear()
            events = self._events[key]
            while events and now - events[0] >= self.window:
                events.popleft()
            if len(events) >= self.limit:
                retry_after = max(1, math.ceil(self.window - (now - events[0])))
                return False, retry_after
            events.append(now)
            return True, 0


class BodyTooLarge(Exception):
    pass


class SecurityMiddleware:
    """ASGI middleware: request id, rate limit, body cap, headers, error envelope."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.limiter = RateLimiter(settings.rate_limit_per_minute)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        request_id = self._request_id(headers)
        scope.setdefault("state", {})["request_id"] = request_id
        path = scope.get("path", "")

        client = scope.get("client")
        client_key = client[0] if client else "unknown"
        allowed, retry_after = self.limiter.allow(client_key)
        if not allowed:
            await self._send_json(
                send,
                429,
                error_body("rate_limited", "too many requests", request_id),
                request_id,
                path,
                extra_headers=[(b"retry-after", str(retry_after).encode())],
            )
            return

        content_length = headers.get("content-length")
        max_bytes = self._body_limit(path)
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError:
                await self._send_json(
                    send, 400, error_body("bad_request", "invalid content-length", request_id), request_id, path
                )
                return
            if declared > max_bytes:
                await self._send_json(
                    send,
                    413,
                    error_body("payload_too_large", "request body exceeds the configured limit", request_id),
                    request_id,
                    path,
                )
                return

        total = 0
        started = False

        async def limited_receive() -> Message:
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > max_bytes:
                    raise BodyTooLarge
            return message

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                response_headers = MutableHeaders(scope=message)
                self._apply_headers(response_headers, request_id, path)
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except BodyTooLarge:
            if not started:
                await self._send_json(
                    send,
                    413,
                    error_body("payload_too_large", "request body exceeds the configured limit", request_id),
                    request_id,
                    path,
                )
        except Exception:
            logger.exception("unhandled error request_id=%s path=%s", request_id, path)
            if not started:
                await self._send_json(
                    send,
                    500,
                    error_body("internal_error", "internal server error", request_id),
                    request_id,
                    path,
                )

    @staticmethod
    def _request_id(headers: Headers) -> str:
        incoming = headers.get("x-request-id", "")
        return incoming if REQUEST_ID_RE.match(incoming) else uuid4().hex

    def _body_limit(self, path: str) -> int:
        if path.startswith("/api/v1/speaking/attempts/") and path.endswith("/audio"):
            return self.settings.max_audio_bytes
        return self.settings.max_request_bytes

    def _apply_headers(self, headers: MutableHeaders, request_id: str, path: str) -> None:
        headers["x-request-id"] = request_id
        headers["x-content-type-options"] = "nosniff"
        headers["x-frame-options"] = "DENY"
        headers["referrer-policy"] = "no-referrer"
        headers["permissions-policy"] = "camera=(), microphone=(), geolocation=()"
        if path.startswith(("/api/", "/health")):
            headers["cache-control"] = "no-store"
            headers["content-security-policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        if self.settings.env == "production":
            headers["strict-transport-security"] = "max-age=31536000; includeSubDomains"

    async def _send_json(
        self,
        send: Send,
        status: int,
        body: dict,
        request_id: str,
        path: str,
        extra_headers: list[tuple[bytes, bytes]] | None = None,
    ) -> None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        raw_headers = [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(payload)).encode()),
        ]
        if extra_headers:
            raw_headers.extend(extra_headers)
        message: Message = {"type": "http.response.start", "status": status, "headers": raw_headers}
        headers = MutableHeaders(scope=message)
        self._apply_headers(headers, request_id, path)
        await send(message)
        await send({"type": "http.response.body", "body": payload})


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(exc.status_code, "http_error")
        detail = exc.detail if isinstance(exc.detail, str) else jsonable_encoder(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(code, detail, get_request_id(request)),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_body(
                "validation_error",
                "request validation failed",
                get_request_id(request),
                details=jsonable_encoder(exc.errors()),
            ),
        )
