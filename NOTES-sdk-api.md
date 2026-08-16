# Verified SDK v2 API (recorded 2026-08-16)

Installed: `mcp` (latest at install time, `>=2.0.0` per pyproject constraint).
Run `.venv/bin/python -c "import mcp; print(mcp.__version__)"` to confirm the
exact pin in your checkout.

## MCPServer

```python
from mcp.server import MCPServer
```

Constructor (abridged to what mcp-gate uses):

```python
MCPServer(
    name: str | None = None,
    instructions: str | None = None,
    token_verifier: TokenVerifier | None = None,   # see "Auth is OAuth-only" below
    *,
    middleware: Sequence[ServerMiddleware[Any]] | None = None,
    auth: AuthSettings | None = None,
    ...
)
```

Public methods used by mcp-gate: `tool()` (decorator), `streamable_http_app()`,
`run()`.

## Auth is OAuth-only — do not use `token_verifier` in phase 1

**Verified by construction:** passing `token_verifier` without `auth=` raises:

```
ValueError: Cannot specify auth_server_provider or token_verifier without auth settings
```

`AuthSettings` requires `issuer_url` and `resource_server_url` — both real
OAuth resource-server concepts (phase 5). There is no way to use
`token_verifier` for a simple static-token check; it is not a generic hook.

**Decision:** phase 1 does NOT use `token_verifier`, `AuthSettings`, or
`get_access_token()` / `mcp.server.auth.middleware.auth_context`. Those are
reserved for the phase-5 OAuth resource-server `Identity` implementation.
Phase 1 authenticates with our own thin Starlette middleware (see
`mcp_gate/asgi_auth.py`, Task 6 revised) that reads the `Authorization` header
directly and resolves it via `Identity.resolve(token)`.

## ServerMiddleware — the request-wrapping hook (used for capability gating)

```python
# mcp/server/context.py
class ServerMiddleware(Protocol[_MwLifespanT]):
    async def __call__(
        self,
        ctx: ServerRequestContext[_MwLifespanT, Any],
        call_next: CallNext,  # Callable[[ctx], Awaitable[HandlerResult]]
    ) -> HandlerResult: ...
```

- Wraps every inbound request/notification: `initialize`, method dispatch,
  params validation, the handler call.
- `ctx.method: str`, `ctx.params: Mapping[str, Any] | None` — available
  **before** validation, so `ctx.method == "tools/call"` and
  `ctx.params["name"]` are readable pre-dispatch.
- `ctx.request_id is None` distinguishes a notification from a request.
- Register via `MCPServer(..., middleware=[instance])`. Listed
  outermost-first.
- Runs for **both stdio and HTTP** — the same code path, so
  `CapabilityMiddleware` needs no transport branching itself; the caller
  resolution it reads (see below) already differs correctly per transport.

`HandlerResult = BaseModel | dict[str, Any] | None`.

**Superseded — see the "CONTRADICTS" section below.** This paragraph
originally claimed that for `tools/list`, the result of `call_next(ctx)` is
a `ListToolsResult`-shaped object with `.tools`, to be filtered before
returning it. That was never checked against a real dispatch and is wrong:
by the time `call_next(ctx)` returns, the SDK has already serialized the
result to its wire `dict` form. Kept here (rather than deleted) as a record
of the wrong assumption that caused the Task 8 defect — do not act on it;
follow the corrected section below instead.

## Caller resolution across transports (the actual mechanism mcp-gate uses)

Since `token_verifier` is off the table for phase 1, mcp-gate carries the
resolved `Caller` in **its own** `contextvars.ContextVar`, not the SDK's:

- **HTTP**: `streamable_http_app()` returns a plain **Starlette** ASGI app
  (verified: `inspect.signature` return type is `Starlette`). mcp-gate wraps
  it with its own ASGI middleware that reads `Authorization: Bearer <token>`,
  calls `await identity.resolve(token)`, and sets mcp-gate's contextvar for
  the duration of the request.
- **stdio**: no ASGI layer exists, so nothing sets the contextvar.
  `CapabilityMiddleware` (a `ServerMiddleware`) falls back to
  `await identity.resolve(None)` whenever the contextvar is unset. This is
  exactly correct: `OpenIdentity.resolve(None)` returns its fixed full-access
  caller (the intended stdio behavior), and `StaticTokenIdentity.resolve(None)`
  returns `ANONYMOUS` (safe if someone mis-pairs it with stdio).

This means one fallback rule handles both transports with no explicit
transport detection: *"read the contextvar; if unset, call
`identity.resolve(None)`."*

## `run()` blocks; use `streamable_http_app()` for an importable ASGI app

**Verified:** `MCPServer.run(transport=...) -> None`. It runs the server
in-place (calls uvicorn internally for HTTP, starts the stdio loop for
stdio) and does not return an app object. Task 10's `asgi_app()` must call:

```python
server.streamable_http_app(stateless_http=True)
```

directly instead of `server.run(transport="streamable-http", mode="stateless")`.
`stdio` still goes through `server.run(transport="stdio")`, which is correct
as originally planned since `run_stdio()` is meant to block.

## `MCPServer.list_tools()` / `.call_tool()` bypass `server.middleware` entirely

**Verified by reading source (`mcp/server/mcpserver/server.py`).** These two
convenience methods call `self._tool_manager.list_tools()` /
`self._tool_manager.call_tool(...)` directly — they never go through
`ServerRunner._compose_server_middleware`. A test that drives gating by
calling them directly on a bare `MCPServer` would pass even if
`CapabilityMiddleware` were never registered at all. Do not use them for an
end-to-end gating test; see below for what does exercise the middleware
chain.

## The real in-process test client: `mcp.client.Client`

`mcp.client.Client(server, mode="legacy")` (also exported as
`mcp.client.client.Client`) is the SDK's own in-process test client, backed
by `mcp.client._memory.InMemoryTransport`. `InMemoryTransport` calls
`actual_server.run(read_stream, write_stream, ...)` on the server's
`_lowlevel_server` — the exact same `serve_dual_era_loop` /
`ServerRunner._compose_server_middleware` path that `run_stdio()` drives for
real stdio (`Server.run()` is a thin wrapper over `serve_dual_era_loop`
either way — verified by reading `mcp/server/lowlevel/server.py`). So
`Client(server, mode="legacy")` is a faithful stand-in for a real stdio
session and does exercise `server.middleware`, unlike `list_tools()` /
`call_tool()` above. `mode="auto"` (the `Client` default) instead drives an
in-process `DirectDispatcher` with no JSON-RPC framing and no initialize
handshake — also runs through the same middleware composition
(`modern_on_request` calls the identical `_compose_server_middleware`), but
is not what stdio actually does, so `test_end_to_end.py` pins `mode="legacy"`
for the stdio-shaped tests.

`Client.list_tools()` returns a `ListToolsResult` (`.tools: list[Tool]`);
`Client.call_tool()` returns a `CallToolResult`. Note `Client.call_tool()`
internally calls `self.session.validate_tool_result`, which itself calls
`list_tools()` again client-side to check the output schema — so a broken
`tools/list` handler also breaks `call_tool()` through this client, even for
a tool the caller is allowed to call.

## `ServerMiddleware`'s `call_next(ctx)` returns an already-serialized `dict`, not a result model — CONTRADICTS the `## ServerMiddleware` note above

**Verified by reading `mcp/server/runner.py` `_on_request`, and by live
reproduction (Task 9).** The innermost handler (`_inner`, the very bottom of
the `call_next` chain every middleware ultimately reaches) does:

```python
result = await entry.handler(ctx, typed_params)
...
return self._serialize(method, version, result)
```

`_serialize` dumps the result to its wire dict form (e.g.
`{"tools": [...]}`) *before* returning up through the middleware chain. This
directly contradicts the earlier note in this file ("the result of
`call_next(ctx)` is a `ListToolsResult`-shaped object with `.tools`") — that
note was apparently never checked against a real dispatch, only assumed.
By the time any `ServerMiddleware.__call__`'s own `call_next(ctx)` call
returns for `tools/list`, the value is a plain `dict`: `.tools` raises
`AttributeError`. This is true on **every** transport and dispatch mode
tested (stdio-shaped legacy `Client`, stdio-shaped `mode="auto"` `Client`,
and real HTTP through `asgi_app`) — `_compose_server_middleware` is shared
by all of them, so there is no dispatch path where the model-object
assumption holds.

Consequence for `mcp_gate/middleware.py`'s `CapabilityMiddleware.__call__`:
`result.tools` / `result.tools = [...]` (lines ~67-68) crashes on every
`tools/list` call once `CapabilityMiddleware` is registered — which
`Gate.build_server()` always does. See task-9-report.md for the full
reproduction; this is a real defect in Task 8, not a wrong assumption in
Task 9's test, and it was left unfixed pending a controller decision.

## `httpx.ASGITransport` sends no lifespan events

**Verified:** `httpx.ASGITransport.__init__` has no `lifespan` parameter (in
this installed httpx version). `streamable_http_app()`'s Starlette app wires
`lifespan=lambda app: session_manager.run()`, and
`StreamableHTTPSessionManager._handle_request` asserts its task group is
initialized — i.e. requires that lifespan to have run — or it raises
`RuntimeError: Task group is not initialized. Make sure to use run().` A
streamable-HTTP test through `httpx.AsyncClient(transport=ASGITransport(...))`
must drive the ASGI lifespan protocol by hand first (send
`lifespan.startup`, wait for `lifespan.startup.complete`, and symmetrically
on teardown) or every request 500s. `test_end_to_end.py`'s
`_run_asgi_lifespan` helper does this; no `asgi-lifespan` dependency needed.

## `streamable_http_app()`'s default `host="127.0.0.1"` DNS-rebinding guard rejects `base_url="http://test"`

**Verified:** `MCPServer.streamable_http_app()` auto-enables
`TransportSecuritySettings(allowed_hosts=["127.0.0.1:*", "localhost:*",
"[::1]:*"], ...)` whenever `host` is left at its default
`"127.0.0.1"`/`"localhost"`/`"::1"`. A request with `Host: test` (what
`httpx.AsyncClient(base_url="http://test")` sends) gets `421 Misdirected
Request: Invalid Host header`. Use a `base_url` whose host is one of the
allowed values with an explicit port, e.g. `http://127.0.0.1:8000` (a bare
`http://127.0.0.1` / `http://localhost` without a port was also rejected in
testing — the allowed-hosts glob apparently expects the `:*` port segment to
actually be present).

## Streamable-HTTP POST responses are SSE-framed, not bare JSON, even for one JSON-RPC call

**Verified:** with `streamable_http_app()`'s default `json_response=False`
(which `asgi_app()` does not override), a `POST /mcp` response body is a
one-shot SSE stream — `event: message\ndata: {...}\n\n` — regardless of the
request's `Accept` header contents. `resp.json()` fails on this body; the
JSON-RPC envelope must be pulled out of the `data:` line by hand. Passing
`json_response=True` to `streamable_http_app()` would presumably avoid this. but
`asgi_app()` (Task 10) does not currently expose that option, and this task
did not change Task 10's code to add it — see task-9-report.md.

## AccessToken (reference only — not used until phase 5)

Pydantic model, fields: `token: str`, `client_id: str`, `scopes: list[str]`,
`expires_at: int | None`, `resource: str | None`, `subject: str | None`,
`claims: dict[str, Any] | None`. Recorded for when phase 5 builds the real
`IdentityTokenVerifier` bridge.
