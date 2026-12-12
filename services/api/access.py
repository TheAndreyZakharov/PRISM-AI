"""Enforce the desktop session and bounded requests at the loopback boundary."""

from collections import deque
from secrets import compare_digest
from time import monotonic

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Receive, Scope, Send

JSON_LIMIT = 1_048_576
UPLOAD_REQUEST_LIMIT = 101_000_000
RESTORE_REQUEST_LIMIT = 8_000_000_100
PUBLIC_PATHS = {"/health", "/ready"}


def error_response(
    status: int, code: str, message: str, **fields: object
) -> JSONResponse:
    return JSONResponse(
        {"code": code, "message": message, **fields},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


class LocalAccess:
    def __init__(self, app: ASGIApp, session_token: str | None) -> None:
        self.app = app
        self.bearer = f"Bearer {session_token}".encode() if session_token else None
        self.requests: deque[float] = deque()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        headers = Headers(scope=scope)
        if not self._is_local(headers):
            await error_response(
                403, "local_request_required", "Запрос должен идти из приложения."
            )(scope, receive, send)
            return
        if request.method == "GET" and request.url.path in PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return
        token = headers.get("authorization", "").encode("latin-1")
        if self.bearer is None or not compare_digest(token, self.bearer):
            response = error_response(
                401, "session_required", "Откройте локальную сессию приложения."
            )
            response.headers["WWW-Authenticate"] = "Bearer"
            await response(scope, receive, send)
            return
        if not self._allow_request():
            response = error_response(
                429,
                "request_rate_limited",
                "Повторите запрос чуть позже.",
                retry_after_seconds=1,
            )
            response.headers["Retry-After"] = "1"
            await response(scope, receive, send)
            return
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            limit = {
                "/v1/imports": UPLOAD_REQUEST_LIMIT,
                "/v1/storage/restore-files": RESTORE_REQUEST_LIMIT,
            }.get(request.url.path, JSON_LIMIT)
            length = headers.get("content-length")
            if length is not None and (
                not length.isascii()
                or not length.isdecimal()
                or len(length) > len(str(limit))
                or int(length) > limit
            ):
                await self._too_large(scope, receive, send)
                return
            if limit == JSON_LIMIT:
                # Buffer bounded JSON before a handler can commit a partial request.
                body = bytearray()
                try:
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > limit:
                            await self._too_large(scope, receive, send)
                            return
                        body.extend(chunk)
                except ClientDisconnect:
                    return

                original_receive = receive
                sent = False

                async def replay():
                    nonlocal sent
                    if sent:
                        return await original_receive()
                    sent = True
                    return {
                        "type": "http.request",
                        "body": bytes(body),
                        "more_body": False,
                    }

                receive = replay
        await self.app(scope, receive, send)

    @staticmethod
    def _is_local(headers: Headers) -> bool:
        host, _, port = headers.get("host", "").partition(":")
        return (
            host in {"127.0.0.1", "localhost"}
            and (not port or port.isdecimal())
            and "origin" not in headers
        )

    def _allow_request(self) -> bool:
        now = monotonic()
        while self.requests and self.requests[0] <= now - 1:
            self.requests.popleft()
        if len(self.requests) >= 60:
            return False
        self.requests.append(now)
        return True

    @staticmethod
    async def _too_large(scope: Scope, receive: Receive, send: Send) -> None:
        await error_response(
            413, "upload_too_large", "Превышен допустимый размер запроса."
        )(scope, receive, send)
