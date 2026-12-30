"""Custom ASGI middleware."""

from __future__ import annotations

import re
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.logging import get_logger, request_id_ctx

_REQUEST_ID_HEADER = "X-Request-ID"
_EDIT_KEY_HEADER = "X-Praxis-Key"
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# POSTs that compute an answer and store nothing.
_STATELESS_POSTS = ("/preview-score", "/playbooks/optimize")
_log = get_logger("praxis.request")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign a request id, bind it to the log context, and log the round-trip.

    An incoming ``X-Request-ID`` header is honoured (useful for tracing across
    services); otherwise a fresh UUID4 is generated. The id is echoed back on
    the response so clients can reference it in bug reports.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        given = request.headers.get(_REQUEST_ID_HEADER, "")
        request_id = given if _SAFE_REQUEST_ID.match(given) else uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        start = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            _log.exception(
                "request.failed",
                method=request.method,
                path=request.url.path,
                duration_ms=duration_ms,
            )
            raise
        finally:
            request_id_ctx.reset(token)

        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers[_REQUEST_ID_HEADER] = request_id
        _log.info(
            "request.completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
        return response


class EditKeyMiddleware(BaseHTTPMiddleware):
    """Require a shared key for requests that change stored data.

    Meant for a public demo, where anyone can explore but only the owner should
    save or delete. It is one shared secret, not user accounts. Without a key,
    nothing can be changed.
    """

    def __init__(self, app, *, key: str | None) -> None:
        super().__init__(app)
        self._key = key.encode() if key else None

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        open_request = request.method in _SAFE_METHODS or (
            request.method == "POST" and request.url.path.endswith(_STATELESS_POSTS)
        )
        if open_request:
            return await call_next(request)
        if self._key is None:
            return JSONResponse({"detail": "This server is read-only."}, 403)
        given = request.headers.get(_EDIT_KEY_HEADER, "").encode()
        if secrets.compare_digest(given, self._key):
            return await call_next(request)
        return JSONResponse({"detail": "This server needs an edit key to save changes."}, 401)
