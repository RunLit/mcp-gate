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
