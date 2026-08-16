"""End-to-end proof that an assembled Gate actually gates a real session.

Unit tests (test_middleware.py, test_gate.py, ...) prove the parts in
isolation. This file proves the wiring: a real MCP client driving a real
`MCPServer` built by `Gate.build_server()`, through the SDK's own request
dispatch and `ServerMiddleware` chain -- not by calling `CapabilityMiddleware`
methods directly, and not by calling `MCPServer.list_tools()` /
`.call_tool()` directly either (see NOTES-sdk-api.md: those two convenience
methods read `self._tool_manager` directly and never go through
`server.middleware`, so calling them would prove nothing about gating).

Two halves:
  - stdio-shaped: `mcp.client.Client(server, mode="legacy")`, backed by the
    SDK's `InMemoryTransport`. This drives `Server.run()` -> the same
    `serve_dual_era_loop` / `ServerRunner` dispatch that `run_stdio()` uses
    for real stdio -- same middleware composition, same result-serialization
    path -- with no ASGI layer, so it exercises the
    `resolve_current_caller` -> `identity.resolve(None)` fallback.
  - HTTP-shaped: real `httpx.AsyncClient` requests against `asgi_app(gate)`,
    exercising `BearerAuthASGIMiddleware`'s header-reading path.

See NOTES-sdk-api.md for the verified shapes this file depends on, and
task-9-report.md for a detailed account of a genuine defect this file found
in `CapabilityMiddleware` (Task 8) while being written.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import anyio
import httpx
import pytest
from mcp.client import Client
from mcp.shared.exceptions import MCPError

from mcp_gate.entrypoints import asgi_app
from mcp_gate.gate import Gate
from mcp_gate.identity import OpenIdentity, StaticTokenIdentity
from mcp_gate.toolkit import Toolkit

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _kit() -> Toolkit:
    kit = Toolkit("mixed")

    @kit.tool(requires=None)
    def greeting() -> str:
        """Greeting."""
        return "hello"

    @kit.tool(requires="read_printer")
    def get_status() -> str:
        """Printer status."""
        return "idle"

    @kit.tool(requires=None)
    def echo(message: str) -> str:
        """Echoes back its argument."""
        return message

    return kit


@asynccontextmanager
async def _run_asgi_lifespan(app):
    """Drive the ASGI lifespan protocol by hand.

    `httpx.ASGITransport` never sends `lifespan.startup` / `lifespan.shutdown`
    (see NOTES-sdk-api.md) -- but `streamable_http_app()`'s Starlette app
    wires its lifespan to `StreamableHTTPSessionManager.run()`, which owns the
    task group `_handle_request` asserts is initialized. Without this, every
    request 500s with "Task group is not initialized." This is boilerplate
    the SDK doesn't ship a test helper for (no `asgi-lifespan` dependency
    here), not gating-related; it exists purely so the HTTP half of this file
    can drive a real request.
    """
    startup_complete = anyio.Event()
    shutdown_requested = anyio.Event()
    shutdown_complete = anyio.Event()
    calls = {"n": 0}

    async def receive():
        calls["n"] += 1
        if calls["n"] == 1:
            return {"type": "lifespan.startup"}
        await shutdown_requested.wait()
        return {"type": "lifespan.shutdown"}

    async def send(message):
        if message["type"] == "lifespan.startup.complete":
            startup_complete.set()
        elif message["type"] == "lifespan.shutdown.complete":
            shutdown_complete.set()

    async with anyio.create_task_group() as tg:
        tg.start_soon(app, {"type": "lifespan"}, receive, send)
        await startup_complete.wait()
        try:
            yield
        finally:
            shutdown_requested.set()
            await shutdown_complete.wait()


async def test_stdio_shaped_session_with_open_identity_sees_gated_tool():
    """No ASGI layer runs here, so this exercises the identity.resolve(None)
    fallback -- the same path stdio takes."""
    gate = Gate("test", [_kit()], OpenIdentity(["read_printer"]))
    server = gate.build_server()

    async with Client(server, mode="legacy") as client:
        result = await client.list_tools()
        names = {t.name for t in result.tools}
        assert names == {"greeting", "get_status", "echo"}

        result = await client.call_tool("get_status", {})
        assert "idle" in str(result)


async def test_stdio_shaped_session_anonymous_sees_only_public_tool():
    gate = Gate("test", [_kit()], StaticTokenIdentity({}))
    server = gate.build_server()

    async with Client(server, mode="legacy") as client:
        result = await client.list_tools()
        names = {t.name for t in result.tools}
        assert names == {"greeting", "echo"}


async def test_stdio_shaped_calling_forbidden_tool_matches_calling_nonexistent_tool():
    """Drives the anti-enumeration property through real `tools/call`
    dispatch (not `CapabilityMiddleware.assert_callable()` directly, and not
    `MCPServer.call_tool()` -- see NOTES-sdk-api.md on why that bypasses
    `server.middleware` entirely). `CapabilityMiddleware.__call__`'s
    `tools/call` branch reads `(ctx.params or {}).get("name")`, an SDK-shape
    assumption; this is the test that would catch a regression there."""
    gate = Gate("test", [_kit()], StaticTokenIdentity({}))
    server = gate.build_server()

    async with Client(server, mode="legacy") as client:
        with pytest.raises(MCPError) as forbidden:
            await client.call_tool("get_status", {})
        with pytest.raises(MCPError) as missing:
            await client.call_tool("no_such_tool", {})

        assert forbidden.value.code == missing.value.code
        assert forbidden.value.message == missing.value.message


async def test_stdio_shaped_parameterized_tool_call_returns_correct_result():
    """A tool with a non-trivial signature, called with a real argument
    through real dispatch -- exercises sync_to_async wrapping a function
    that takes a parameter (Gate.build_server() only ever tested zero-arg
    tools before this)."""
    gate = Gate("test", [_kit()], StaticTokenIdentity({}))
    server = gate.build_server()

    async with Client(server, mode="legacy") as client:
        result = await client.call_tool("echo", {"message": "round-trip-me"})
        assert "round-trip-me" in str(result)


async def test_http_request_with_valid_bearer_sees_gated_tool():
    identity = StaticTokenIdentity({"secret": ("rnl", ["read_printer"])})
    gate = Gate("test", [_kit()], identity)
    app = asgi_app(gate)

    async with _run_asgi_lifespan(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client:
            resp = await client.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer secret",
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            assert resp.status_code == 200
            body = _parse_jsonrpc_response(resp.text)
            names = {t["name"] for t in body["result"]["tools"]}
            assert names == {"greeting", "get_status", "echo"}


async def test_http_request_with_no_bearer_sees_only_public_tool():
    identity = StaticTokenIdentity({"secret": ("rnl", ["read_printer"])})
    gate = Gate("test", [_kit()], identity)
    app = asgi_app(gate)

    async with _run_asgi_lifespan(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as client:
            resp = await client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            assert resp.status_code == 200
            body = _parse_jsonrpc_response(resp.text)
            names = {t["name"] for t in body["result"]["tools"]}
            assert names == {"greeting", "echo"}


def _parse_jsonrpc_response(text: str) -> dict:
    """Extract the JSON-RPC envelope from a streamable-HTTP response.

    `streamable_http_app()` defaults to `json_response=False` (see
    NOTES-sdk-api.md), so a POST to /mcp answers with a one-shot SSE stream
    (`event: message\\ndata: {...}`) rather than a bare JSON body, even when
    the client's Accept header includes `application/json`. `resp.json()`
    cannot parse that; pull the `data:` line's payload out by hand instead.
    """
    import json

    for line in text.splitlines():
        if line.startswith("data:"):
            return json.loads(line[len("data:") :].strip())
    return json.loads(text)
