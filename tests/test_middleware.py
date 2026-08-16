import pytest

from mcp_gate.caller import ANONYMOUS, Caller
from mcp_gate.gate import Gate
from mcp_gate.identity import StaticTokenIdentity
from mcp_gate.middleware import CapabilityMiddleware, ToolNotVisible
from mcp_gate.toolkit import Toolkit


def _gate() -> Gate:
    kit = Toolkit("mixed")

    @kit.tool(requires=None)
    def greeting() -> str:
        """Greeting."""
        return "hello"

    @kit.tool(requires="read_printer")
    def get_status() -> str:
        """Printer status."""
        return "idle"

    return Gate("test", [kit], StaticTokenIdentity({}))


def test_filter_list_hides_tools_the_caller_cannot_see():
    mw = CapabilityMiddleware(_gate())
    names = mw.filter_tool_names(["greeting", "get_status"], ANONYMOUS)
    assert names == ["greeting"]


def test_filter_list_keeps_tools_the_caller_can_see():
    mw = CapabilityMiddleware(_gate())
    caller = Caller(subject="rnl", capabilities=frozenset({"read_printer"}), is_anonymous=False)
    names = mw.filter_tool_names(["greeting", "get_status"], caller)
    assert names == ["greeting", "get_status"]


def test_calling_a_hidden_tool_raises_tool_not_visible():
    mw = CapabilityMiddleware(_gate())
    with pytest.raises(ToolNotVisible):
        mw.assert_callable("get_status", ANONYMOUS)


def test_calling_a_permitted_tool_is_allowed():
    mw = CapabilityMiddleware(_gate())
    caller = Caller(subject="rnl", capabilities=frozenset({"read_printer"}), is_anonymous=False)
    mw.assert_callable("get_status", caller)


def test_calling_an_unknown_tool_raises_tool_not_visible():
    mw = CapabilityMiddleware(_gate())
    with pytest.raises(ToolNotVisible):
        mw.assert_callable("no_such_tool", ANONYMOUS)


def test_hidden_and_nonexistent_tools_are_indistinguishable():
    """A caller must not be able to probe for tools above their tier."""
    mw = CapabilityMiddleware(_gate())
    with pytest.raises(ToolNotVisible) as hidden:
        mw.assert_callable("get_status", ANONYMOUS)
    with pytest.raises(ToolNotVisible) as missing:
        mw.assert_callable("no_such_tool", ANONYMOUS)
    assert str(hidden.value) == str(missing.value)


def test_tool_not_visible_carries_a_real_jsonrpc_error_code():
    """ToolNotVisible must map to a real JSON-RPC error code (METHOD_NOT_FOUND,
    -32601) rather than the dispatcher's generic code=0 catch-all -- and both
    raise sites must still produce a byte-identical code and message, or this
    fix would have broken the anti-enumeration property it must not touch."""
    mw = CapabilityMiddleware(_gate())
    with pytest.raises(ToolNotVisible) as hidden:
        mw.assert_callable("get_status", ANONYMOUS)
    with pytest.raises(ToolNotVisible) as missing:
        mw.assert_callable("no_such_tool", ANONYMOUS)
    assert hidden.value.code == -32601
    assert hidden.value.code == missing.value.code
    assert hidden.value.message == missing.value.message
