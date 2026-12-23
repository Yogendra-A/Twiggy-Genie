from contextlib import asynccontextmanager
import json
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import get_settings


class MCPToolError(Exception):
    def __init__(self, code: str, message: str, details: Any = None) -> None:
        self.code = code
        self.message = message
        self.details = details
        super().__init__(message)


class InternalMCPClient:
    """Authenticated internal MCP client connecting over Streamable HTTP (/mcp)."""

    def __init__(self, bearer_token: str, mcp_url: str | None = None) -> None:
        self._bearer_token = bearer_token
        self._mcp_url = mcp_url or get_settings().mcp_internal_url

    @asynccontextmanager
    async def _session(self):
        # Forward bearer token only in HTTP Authorization header; never log or persist it.
        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {self._bearer_token}"},
            timeout=20.0,
        ) as http_client:
            async with streamable_http_client(
                self._mcp_url, http_client=http_client
            ) as (read_stream, write_stream, _):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session

    async def list_tools(self) -> list[dict[str, Any]]:
        async with self._session() as session:
            res = await session.list_tools()
            return [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "inputSchema": t.inputSchema,
                }
                for t in res.tools
            ]

    async def call_tool(
        self, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        async with self._session() as session:
            result = await session.call_tool(tool_name, arguments)

        if result.isError:
            text = result.content[0].text if result.content else ""
            start = text.find("{")
            if start != -1:
                try:
                    err_obj = json.loads(text[start:]).get("error", {})
                    raise MCPToolError(
                        code=str(err_obj.get("code", "MCP_TOOL_ERROR")),
                        message=str(err_obj.get("message", text)),
                        details=err_obj.get("details"),
                    )
                except json.JSONDecodeError:
                    pass
            raise MCPToolError(code="MCP_TOOL_ERROR", message=text or "Tool call failed")

        if result.structuredContent is not None:
            if not isinstance(result.structuredContent, dict):
                raise MCPToolError(
                    code="INVALID_TOOL_RESPONSE",
                    message="MCP tool returned unexpected response structure",
                )
            return result.structuredContent

        if result.content:
            try:
                parsed = json.loads(result.content[0].text)
                if isinstance(parsed, dict):
                    return parsed
            except (json.JSONDecodeError, AttributeError) as exc:
                raise MCPToolError(
                    code="INVALID_TOOL_RESPONSE",
                    message="MCP tool returned non-JSON response",
                ) from exc

        raise MCPToolError(
            code="EMPTY_TOOL_RESPONSE",
            message="MCP tool returned an empty response",
        )
