"""Per-request capability enforcement, wired as an SDK ServerMiddleware.

Two duties, and both are required. Filtering tools/list is what stops a caller
learning that a tool exists. Guarding tools/call is what stops them invoking
it anyway -- filtering alone is presentation, not security. Both read the
caller through resolve_current_caller (Task 6), which already resolves
correctly for stdio and HTTP with no transport check here.
"""

from __future__ import annotations

from mcp.shared.exceptions import MCPError
from mcp_types import METHOD_NOT_FOUND

from mcp_gate.asgi_auth import resolve_current_caller
from mcp_gate.caller import Caller, caller_may_use
from mcp_gate.gate import Gate


class ToolNotVisible(MCPError):
    """Raised for a tool the caller may not use, or that does not exist.

    Deliberately one exception for both cases: distinguishing them would let a
    caller enumerate tools above their tier by reading error messages.

    Subclasses the SDK's `MCPError` (rather than a bare `Exception`) so the
    dispatcher's handler_exception_to_error_data() picks up its `.error`
    (code=METHOD_NOT_FOUND, i.e. -32601, a real JSON-RPC error code) instead
    of falling through to the dispatcher's generic code=0 catch-all. Both
    raise sites (forbidden tool, nonexistent tool) construct this with no
    arguments, so both still produce a byte-identical code AND message --
    the anti-enumeration property this class exists for is unaffected.
    """

    MESSAGE = "Unknown tool"

    def __init__(self) -> None:
        super().__init__(code=METHOD_NOT_FOUND, message=self.MESSAGE)


class CapabilityMiddleware:
    """Applies a Gate's capability rules to one request's caller."""

    def __init__(self, gate: Gate) -> None:
        self._by_name = {spec.name: spec for spec in gate.specs}
        self._identity = gate.identity

    def filter_tool_names(self, names: list[str], caller: Caller) -> list[str]:
        return [
            name
            for name in names
            if (spec := self._by_name.get(name)) is not None
            and caller_may_use(spec, caller)
        ]

    def assert_callable(self, name: str, caller: Caller) -> None:
        spec = self._by_name.get(name)
        if spec is None or not caller_may_use(spec, caller):
            raise ToolNotVisible()

    async def __call__(self, ctx, call_next):
        """The SDK ServerMiddleware hook: (ctx, call_next) -> HandlerResult.

        tools/call is checked before call_next runs, so a forbidden call never
        reaches the tool body. tools/list is filtered after call_next returns.
        By the time call_next(ctx) returns, the SDK has already serialized the
        result to its wire form -- a plain dict shaped like
        {"tools": [{"name": ..., ...}, ...]} -- not a ListToolsResult model,
        so filtering mutates that dict's "tools" list of dicts, keyed by
        "name", in place.
        """
        caller = await resolve_current_caller(self._identity)

        if ctx.method == "tools/call":
            name = (ctx.params or {}).get("name")
            self.assert_callable(name, caller)
            return await call_next(ctx)

        result = await call_next(ctx)

        if ctx.method == "tools/list" and result is not None:
            tools = result["tools"]
            visible = set(self.filter_tool_names([t["name"] for t in tools], caller))
            result["tools"] = [t for t in tools if t["name"] in visible]

        return result
