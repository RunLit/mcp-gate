"""HTTP-transport caller resolution, kept separate from the SDK's OAuth-only
auth machinery.

The SDK's own token_verifier requires a real OAuth issuer (AuthSettings),
which phase 1's plain bearer tokens do not have. So this module owns caller
resolution itself: an ASGI middleware reads the bearer token, resolves it via
an Identity, and stores the result in a contextvar that CapabilityMiddleware
reads. On stdio nothing sets the contextvar; callers fall back to
identity.resolve(None), which is why OpenIdentity's fixed caller and
StaticTokenIdentity's anonymous-on-no-token both do the right thing with no
transport branching anywhere in this module or in CapabilityMiddleware.
"""

from __future__ import annotations

import contextvars

from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_gate.caller import Caller
from mcp_gate.identity import Identity

_caller_var: contextvars.ContextVar[Caller | None] = contextvars.ContextVar(
    "mcp_gate_caller", default=None
)


async def resolve_current_caller(identity: Identity) -> Caller:
    """The Caller for the in-flight request, or the no-token resolution if
    no ASGI middleware ran for this request (stdio, or an in-process test
    session with no ASGI layer at all)."""
    caller = _caller_var.get()
    if caller is not None:
        return caller
    return await identity.resolve(None)


def _extract_bearer_token(headers: list[tuple[bytes, bytes]]) -> str | None:
    for key, value in headers:
        if key.lower() == b"authorization":
            text = value.decode("latin-1")
            if text.lower().startswith("bearer "):
                return text[len("bearer "):].strip()
            return None
    return None


class BearerAuthASGIMiddleware:
    """Resolves the caller from the Authorization header for one HTTP request."""

    def __init__(self, app: ASGIApp, identity: Identity) -> None:
        self._app = app
        self._identity = identity

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        token = _extract_bearer_token(scope.get("headers", []))
        caller = await self._identity.resolve(token)
        reset = _caller_var.set(caller)
        try:
            await self._app(scope, receive, send)
        finally:
            _caller_var.reset(reset)
