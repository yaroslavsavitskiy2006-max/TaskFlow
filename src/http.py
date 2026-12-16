"""One bounded read for JSON bodies, including requests without Content-Length."""

import json
import re
import time
from uuid import uuid4

from psycopg import OperationalError
from psycopg_pool import PoolTimeout
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Receive, Scope, Send

from src.errors import Problem


class RequestMiddleware:
    def __init__(self, app: ASGIApp, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = time.monotonic()
        headers = Headers(scope=scope)
        rid = headers.get("x-request-id", "")
        if not re.fullmatch(r"[\x20-\x7e]{1,200}", rid):
            rid = str(uuid4())
        status = None
        failure = None

        async def emit(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                out = MutableHeaders(scope=message)
                out["X-Request-ID"] = rid
                out["X-Content-Type-Options"] = "nosniff"
                out["X-Frame-Options"] = "DENY"
            await send(message)

        try:
            if int(headers.get("content-length", "0")) > self.limit:
                raise Problem(413)
            data = bytearray()
            while True:
                chunk = await receive()
                if chunk["type"] == "http.disconnect":
                    return
                data.extend(chunk.get("body", b""))
                if len(data) > self.limit:
                    raise Problem(413)
                if not chunk.get("more_body"):
                    break
            pending = True

            async def replay():
                nonlocal pending
                if pending:
                    pending = False
                    return {"type": "http.request", "body": bytes(data), "more_body": False}
                return await receive()

            await self.app(scope, replay, emit)
        except Exception as exc:
            if status is not None:
                raise
            if isinstance(exc, Problem):
                error = exc
            else:
                failure = type(exc).__name__
                error = Problem(503 if isinstance(exc, (OperationalError, PoolTimeout)) else 500)
            await error.response()(scope, receive, emit)
        finally:
            record = dict(
                method=scope["method"],
                path=scope["path"],
                status=status or 499,
                duration_ms=round((time.monotonic() - start) * 1000, 3),
                request_id=rid,
                user_id=scope.get("state", {}).get("user_id"),
            )
            if failure:
                record["exception"] = failure
            print(json.dumps(record, ensure_ascii=False), flush=True)
