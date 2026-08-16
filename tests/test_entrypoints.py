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
