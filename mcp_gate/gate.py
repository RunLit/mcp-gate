"""Assembles toolkits, an Identity, and the SDK into one server.

Everything host-specific arrives through the constructor, so the same Gate
code serves a standalone single-owner deployment and a multi-tier one.
"""

from __future__ import annotations

import inspect
from collections.abc import Sequence

from asgiref.sync import sync_to_async
from mcp.server import MCPServer

from mcp_gate.caller import Caller, visible_tools
from mcp_gate.identity import Identity
from mcp_gate.toolkit import ToolSpec, Toolkit


class Gate:
    """A capability-gated MCP server built from one or more toolkits."""

    def __init__(
        self,
        name: str,
        toolkits: Sequence[Toolkit],
        identity: Identity,
        instructions: str = "",
    ) -> None:
        self.name = name
        self.identity = identity
        self.instructions = instructions
        self._specs = self._merge(toolkits)

    @staticmethod
    def _merge(toolkits: Sequence[Toolkit]) -> tuple[ToolSpec, ...]:
        merged: dict[str, ToolSpec] = {}
        for kit in toolkits:
            for spec in kit.tools:
                if spec.name in merged:
                    raise ValueError(
                        f"Tool names collide on {spec.name!r}; mount one "
                        "toolkit with .prefixed()"
                    )
                merged[spec.name] = spec
        return tuple(merged.values())

    @property
    def specs(self) -> tuple[ToolSpec, ...]:
        return self._specs

    def visible_to(self, caller: Caller) -> tuple[ToolSpec, ...]:
        return visible_tools(self._specs, caller)

    def build_server(self) -> MCPServer:
        """Register every tool on a new MCPServer.

        Sync tool bodies are wrapped so blocking ORM calls run in a thread
        rather than stalling the event loop. No token_verifier is set here --
        see Task 6: phase 1's plain bearer tokens are resolved by an ASGI
        wrapper, not the SDK's OAuth-only auth subsystem.

        CapabilityMiddleware is attached here so every tool registered below
        is actually enforced -- without it, registration alone makes every
        tool callable by anyone regardless of capability.
        """
        from mcp_gate.middleware import CapabilityMiddleware  # local import: middleware.py imports Gate

        server = MCPServer(
            self.name,
            instructions=self.instructions,
            middleware=[CapabilityMiddleware(self)],
        )
        for spec in self._specs:
            handler = spec.fn
            if not inspect.iscoroutinefunction(handler):
                handler = sync_to_async(handler)
            server.tool(name=spec.name, description=spec.description)(handler)
        return server
