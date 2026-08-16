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

from mcp_gate.asgi_auth import BearerAuthASGIMiddleware
from mcp_gate.gate import Gate


def asgi_app(gate: Gate):
    """Return a stateless streamable-HTTP ASGI app for `gate`, with bearer-token
    caller resolution wrapped around it."""
    app = gate.build_server().streamable_http_app(stateless_http=True)
    return BearerAuthASGIMiddleware(app, gate.identity)


def run_stdio(gate: Gate) -> None:
    """Run `gate` on stdio. Blocks until the client disconnects."""
    gate.build_server().run(transport="stdio")
