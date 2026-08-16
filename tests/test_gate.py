import pytest

from mcp_gate.caller import ANONYMOUS, Caller
from mcp_gate.gate import Gate
from mcp_gate.identity import StaticTokenIdentity
from mcp_gate.toolkit import Toolkit


def _printer_kit() -> Toolkit:
    kit = Toolkit("printer")

    @kit.tool(requires="read_printer")
    def get_status() -> str:
        """Printer status."""
        return "idle"

    return kit


def _public_kit() -> Toolkit:
    kit = Toolkit("public")

    @kit.tool(requires=None)
    def greeting() -> str:
        """Greeting."""
        return "hello"

    return kit


def test_gate_collects_tools_from_every_toolkit():
    gate = Gate("test", [_printer_kit(), _public_kit()], StaticTokenIdentity({}))
    assert {s.name for s in gate.specs} == {"get_status", "greeting"}


def test_colliding_tool_names_across_toolkits_are_rejected():
    with pytest.raises(ValueError, match="collide"):
        Gate("test", [_printer_kit(), _printer_kit()], StaticTokenIdentity({}))


def test_prefixing_resolves_a_collision():
    gate = Gate(
        "test",
        [_printer_kit(), _printer_kit().prefixed("b_")],
        StaticTokenIdentity({}),
    )
    assert {s.name for s in gate.specs} == {"get_status", "b_get_status"}


def test_anonymous_caller_sees_only_public_tools():
    gate = Gate("test", [_printer_kit(), _public_kit()], StaticTokenIdentity({}))
    assert [s.name for s in gate.visible_to(ANONYMOUS)] == ["greeting"]


def test_capable_caller_sees_gated_tools():
    gate = Gate("test", [_printer_kit(), _public_kit()], StaticTokenIdentity({}))
    caller = Caller(subject="rnl", capabilities=frozenset({"read_printer"}), is_anonymous=False)
    assert {s.name for s in gate.visible_to(caller)} == {"get_status", "greeting"}


def test_build_server_returns_an_mcp_server():
    from mcp.server import MCPServer

    gate = Gate("test", [_public_kit()], StaticTokenIdentity({}))
    assert isinstance(gate.build_server(), MCPServer)
