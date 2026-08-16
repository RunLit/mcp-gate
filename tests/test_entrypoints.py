from mcp_gate.asgi_auth import BearerAuthASGIMiddleware
from mcp_gate.entrypoints import asgi_app
from mcp_gate.gate import Gate
from mcp_gate.identity import OpenIdentity
from mcp_gate.toolkit import Toolkit


def _gate() -> Gate:
    kit = Toolkit("public")

    @kit.tool(requires=None)
    def greeting() -> str:
        """Greeting."""
        return "hello"

    return Gate("test", [kit], OpenIdentity([]))


def test_asgi_app_is_callable_with_three_arguments():
    app = asgi_app(_gate())
    assert callable(app)
    assert isinstance(app, BearerAuthASGIMiddleware)


def test_asgi_app_passes_extra_kwargs_through_to_streamable_http_app():
    """`asgi_app(gate, **kwargs)` must forward kwargs (e.g. `host`,
    `transport_security`) to `MCPServer.streamable_http_app()` -- otherwise
    a production deployment behind nginx has no way to widen the default
    DNS-rebinding allowed_hosts guard and every request gets a 421."""
    gate = _gate()
    server = gate.build_server()
    seen_kwargs = {}
    original = server.streamable_http_app

    def spy(**kwargs):
        seen_kwargs.update(kwargs)
        return original(**kwargs)

    server.streamable_http_app = spy
    gate.build_server = lambda: server

    asgi_app(gate, host="0.0.0.0", streamable_http_path="/custom-mcp")

    assert seen_kwargs["stateless_http"] is True
    assert seen_kwargs["host"] == "0.0.0.0"
    assert seen_kwargs["streamable_http_path"] == "/custom-mcp"
