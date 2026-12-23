from contextvars import ContextVar
import json
from uuid import UUID

from sqlalchemy import select
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import AsyncSessionLocal

# Request-scoped authenticated user ID; isolated per asyncio task, never global mutable state.
_mcp_user_id_ctx: ContextVar[UUID | None] = ContextVar("mcp_user_id", default=None)


def get_mcp_user_id() -> UUID:
    user_id = _mcp_user_id_ctx.get()
    if user_id is None:
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Authenticated MCP user context is missing",
            status_code=401,
        )
    return user_id


class MCPAuthMiddleware:
    """ASGI middleware enforcing Bearer JWT authentication on /mcp requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not (path == "/mcp" or path.startswith("/mcp/")):
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers", [])
        }
        auth_header = headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            resp = JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "AUTHENTICATION_REQUIRED",
                        "message": "Missing or invalid Bearer token",
                    }
                },
            )
            await resp(scope, receive, send)
            return

        try:
            payload = decode_access_token(token.strip())
            user_id = UUID(str(payload["sub"]))
        except (AppError, ValueError):
            resp = JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "INVALID_TOKEN",
                        "message": "Invalid or expired authentication token",
                    }
                },
            )
            await resp(scope, receive, send)
            return

        async with AsyncSessionLocal() as session:
            user_exists = await session.scalar(select(User.id).where(User.id == user_id))

        if user_exists is None:
            resp = JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "USER_NOT_FOUND",
                        "message": "Authenticated user not found",
                    }
                },
            )
            await resp(scope, receive, send)
            return

        ctx_token = _mcp_user_id_ctx.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            _mcp_user_id_ctx.reset(ctx_token)


def format_mcp_error(code: str, message: str, details: object | None = None) -> str:
    payload: dict[str, object] = {"error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details  # type: ignore[index]
    return json.dumps(payload)
