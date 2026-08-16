import pytest

from mcp_gate.asgi_auth import BearerAuthASGIMiddleware, resolve_current_caller
from mcp_gate.caller import ANONYMOUS
from mcp_gate.identity import OpenIdentity, StaticTokenIdentity

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_no_asgi_layer_falls_back_to_resolve_none():
    caller = await resolve_current_caller(OpenIdentity(["read_printer"]))
    assert caller.capabilities == frozenset({"read_printer"})


async def test_static_identity_fallback_with_no_request_is_anonymous():
    caller = await resolve_current_caller(StaticTokenIdentity({"tok": ("rnl", ["read_printer"])}))
    assert caller == ANONYMOUS


async def test_middleware_sets_caller_for_valid_bearer_token():
    identity = StaticTokenIdentity({"secret": ("rnl", ["read_printer"])})
    seen = {}

    async def inner_app(scope, receive, send):
        seen["caller"] = await resolve_current_caller(identity)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = BearerAuthASGIMiddleware(inner_app, identity)
    scope = {"type": "http", "headers": [(b"authorization", b"Bearer secret")]}

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    await app(scope, receive, send)

    assert seen["caller"].subject == "rnl"
    assert seen["caller"].capabilities == frozenset({"read_printer"})


async def test_middleware_leaves_caller_anonymous_for_missing_header():
    identity = StaticTokenIdentity({"secret": ("rnl", ["read_printer"])})
    seen = {}

    async def inner_app(scope, receive, send):
        seen["caller"] = await resolve_current_caller(identity)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = BearerAuthASGIMiddleware(inner_app, identity)
    scope = {"type": "http", "headers": []}

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    await app(scope, receive, send)

    assert seen["caller"] == ANONYMOUS


async def test_middleware_resolves_non_ascii_bearer_token_to_anonymous():
    """A crafted header byte above 0x7F must not crash the middleware.

    _extract_bearer_token decodes the raw header as latin-1, so a header
    like b"Bearer \\xff" reaches Identity.resolve() as a non-ASCII str.
    Before the fix, StaticTokenIdentity.resolve() called
    hmac.compare_digest(str, str) on it, which raises TypeError for
    non-ASCII str input -- and that TypeError would propagate straight out
    of __call__ as a bare 500, since this middleware sits outside
    Starlette's own exception handling. This proves the whole path (identity
    comparing bytes, and the middleware's belt-and-suspenders try/except)
    resolves to ANONYMOUS instead of raising.
    """
    identity = StaticTokenIdentity({"secret": ("rnl", ["read_printer"])})
    seen = {}

    async def inner_app(scope, receive, send):
        seen["caller"] = await resolve_current_caller(identity)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = BearerAuthASGIMiddleware(inner_app, identity)
    scope = {"type": "http", "headers": [(b"authorization", b"Bearer \xff\xfe")]}

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    await app(scope, receive, send)

    assert seen["caller"] == ANONYMOUS


async def test_middleware_falls_back_to_anonymous_when_identity_raises():
    """A host-supplied Identity that misbehaves (e.g. a DB-backed one when
    Postgres is unreachable) must not crash the middleware either -- this is
    belt-and-suspenders on top of the non-ASCII fix above, for identities
    mcp-gate does not control."""

    class BrokenIdentity:
        async def resolve(self, token):
            raise RuntimeError("boom")

    identity = BrokenIdentity()
    seen = {}

    async def inner_app(scope, receive, send):
        seen["caller"] = await resolve_current_caller(identity)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = BearerAuthASGIMiddleware(inner_app, identity)
    scope = {"type": "http", "headers": [(b"authorization", b"Bearer whatever")]}

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    await app(scope, receive, send)

    assert seen["caller"] == ANONYMOUS


async def test_resolve_current_caller_ignores_a_caller_set_by_a_different_identity():
    """The contextvar entry is keyed to the Identity that set it. If a
    different Identity asks for the current caller, it must not see the
    other Identity's resolved Caller -- this is the guard against a
    hypothetical nested-Gate privilege transfer (see asgi_auth.py's
    `_caller_var` docstring)."""
    identity_a = StaticTokenIdentity({"secret": ("rnl", ["control_devices"])})
    identity_b = StaticTokenIdentity({})  # a distinct Identity instance
    seen = {}

    async def inner_app(scope, receive, send):
        # identity_b did not resolve this request -- middleware only ran
        # identity_a -- so it must fall back to identity_b.resolve(None),
        # not reuse identity_a's elevated Caller.
        seen["caller_for_b"] = await resolve_current_caller(identity_b)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = BearerAuthASGIMiddleware(inner_app, identity_a)
    scope = {"type": "http", "headers": [(b"authorization", b"Bearer secret")]}

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    await app(scope, receive, send)

    assert seen["caller_for_b"] == ANONYMOUS
    assert seen["caller_for_b"].capabilities == frozenset()


async def test_non_http_scope_passes_through_untouched():
    identity = OpenIdentity(["x"])
    called = {}

    async def inner_app(scope, receive, send):
        called["yes"] = True

    app = BearerAuthASGIMiddleware(inner_app, identity)

    async def receive():
        return {}

    async def send(message):
        pass

    await app({"type": "lifespan"}, receive, send)
    assert called.get("yes") is True
