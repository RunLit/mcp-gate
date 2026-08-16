"""Capability-gated, multi-toolkit MCP serving on top of the official SDK."""

from mcp_gate.asgi_auth import BearerAuthASGIMiddleware, resolve_current_caller
from mcp_gate.caller import ANONYMOUS, Caller, caller_may_use, visible_tools
from mcp_gate.entrypoints import asgi_app, run_stdio
from mcp_gate.gate import Gate
from mcp_gate.identity import Identity, OpenIdentity, StaticTokenIdentity
from mcp_gate.middleware import CapabilityMiddleware, ToolNotVisible
from mcp_gate.toolkit import ToolSpec, Toolkit

__all__ = [
    "ANONYMOUS",
    "BearerAuthASGIMiddleware",
    "Caller",
    "CapabilityMiddleware",
    "Gate",
    "Identity",
    "OpenIdentity",
    "StaticTokenIdentity",
    "ToolSpec",
    "ToolNotVisible",
    "Toolkit",
    "asgi_app",
    "caller_may_use",
    "resolve_current_caller",
    "run_stdio",
    "visible_tools",
]
