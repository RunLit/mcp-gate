"""The two ways a Gate gets served.

HTTP is stateless because the 2026-07-28 protocol removed sessions; that is
what lets several processes serve the same endpoint with no shared store.
BearerAuthASGIMiddleware is what actually authenticates an HTTP request --
see Task 6 for why the SDK's own auth subsystem isn't used here.

stdio carries no HTTP headers and this middleware never runs for it -- the
process boundary is the trust boundary. Pair stdio with OpenIdentity and never
expose stdio itself over a network.
"""

from __future__ import annotations

from typing import Any

from mcp_gate.asgi_auth import BearerAuthASGIMiddleware
from mcp_gate.gate import Gate


def asgi_app(gate: Gate, **streamable_http_kwargs: Any):
    """Return a stateless streamable-HTTP ASGI app for `gate`, with bearer-token
    caller resolution wrapped around it.

    `**streamable_http_kwargs` passes straight through to
    `MCPServer.streamable_http_app()` (e.g. `host`, `transport_security`,
    `json_response`, `streamable_http_path`, `max_request_body_size`). This
    matters in particular for `host` / `transport_security`:
    `streamable_http_app()` auto-enables a DNS-rebinding guard
    (`TransportSecuritySettings(allowed_hosts=["127.0.0.1:*", "localhost:*",
    "[::1]:*"])`) whenever `host` is left at its default, so a production
    deployment behind nginx (or similar) fronting a real domain would get a
    421 Misdirected Request on every request unless the caller passes e.g.
    `transport_security=TransportSecuritySettings(allowed_hosts=[...])` or
    an explicit `host` here. See NOTES-sdk-api.md.
    """
    app = gate.build_server().streamable_http_app(
        stateless_http=True, **streamable_http_kwargs
    )
    return BearerAuthASGIMiddleware(app, gate.identity)


def run_stdio(gate: Gate) -> None:
    """Run `gate` on stdio. Blocks until the client disconnects."""
    gate.build_server().run(transport="stdio")
