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

`HandlerResult = BaseModel | dict[str, Any] | None`. For `tools/list`, the
result of `call_next(ctx)` is a `ListToolsResult`-shaped object with `.tools`;
filter that list before returning it.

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

## AccessToken (reference only — not used until phase 5)

Pydantic model, fields: `token: str`, `client_id: str`, `scopes: list[str]`,
`expires_at: int | None`, `resource: str | None`, `subject: str | None`,
`claims: dict[str, Any] | None`. Recorded for when phase 5 builds the real
`IdentityTokenVerifier` bridge.
