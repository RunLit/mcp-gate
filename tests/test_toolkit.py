import pytest

from mcp_gate.toolkit import Toolkit


def test_tool_is_registered_with_its_capability():
    kit = Toolkit("printer")

    @kit.tool(requires="read_printer")
    def get_status() -> str:
        """Get printer status."""
        return "idle"

    assert len(kit.tools) == 1
    spec = kit.tools[0]
    assert spec.name == "get_status"
    assert spec.requires == "read_printer"
    assert spec.description == "Get printer status."


def test_decorator_returns_the_original_function():
    kit = Toolkit("printer")

    @kit.tool(requires=None)
    def greet() -> str:
        """Say hello."""
        return "hello"

    assert greet() == "hello"


def test_public_tool_records_none_capability():
    kit = Toolkit("public")

    @kit.tool(requires=None)
    def ping() -> str:
        """Ping."""
        return "pong"

    assert kit.tools[0].requires is None


def test_explicit_name_overrides_function_name():
    kit = Toolkit("printer")

    @kit.tool(requires="read_printer", name="printer_status")
    def get_status() -> str:
        """Get printer status."""
        return "idle"

    assert kit.tools[0].name == "printer_status"


def test_duplicate_tool_name_is_rejected():
    kit = Toolkit("printer")

    @kit.tool(requires="read_printer")
    def get_status() -> str:
        """First."""
        return "a"

    with pytest.raises(ValueError, match="already registered"):

        @kit.tool(requires="read_printer", name="get_status")
        def other() -> str:
            """Second."""
            return "b"


def test_tool_without_docstring_is_rejected():
    kit = Toolkit("printer")

    with pytest.raises(ValueError, match="docstring"):

        @kit.tool(requires="read_printer")
        def undocumented() -> str:
            return "x"


def test_prefixed_renames_tools_without_mutating_the_original():
    kit = Toolkit("printer")

    @kit.tool(requires="read_printer")
    def get_status() -> str:
        """Get printer status."""
        return "idle"

    prefixed = kit.prefixed("printer_")

    assert [t.name for t in prefixed.tools] == ["printer_get_status"]
    assert [t.name for t in kit.tools] == ["get_status"]
    assert prefixed.tools[0].requires == "read_printer"
    assert prefixed.tools[0].fn is kit.tools[0].fn
