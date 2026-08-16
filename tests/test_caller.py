import pytest

from mcp_gate.caller import ANONYMOUS, Caller, caller_may_use, visible_tools
from mcp_gate.toolkit import ToolSpec


def _spec(name: str, requires: str | None) -> ToolSpec:
    return ToolSpec(name=name, fn=lambda: "x", requires=requires, description="d")


PUBLIC = _spec("ping", None)
READ = _spec("read_solar", "read_solar")
CONTROL = _spec("reboot", "control_devices")
ALL = [PUBLIC, READ, CONTROL]


def test_anonymous_sees_only_public_tools():
    assert [s.name for s in visible_tools(ALL, ANONYMOUS)] == ["ping"]


def test_caller_sees_public_plus_granted_capabilities():
    caller = Caller(subject="rnl", capabilities=frozenset({"read_solar"}), is_anonymous=False)
    assert [s.name for s in visible_tools(ALL, caller)] == ["ping", "read_solar"]


def test_caller_with_all_capabilities_sees_everything():
    caller = Caller(
        subject="rnl",
        capabilities=frozenset({"read_solar", "control_devices"}),
        is_anonymous=False,
    )
    assert len(visible_tools(ALL, caller)) == 3


def test_unknown_capability_grants_nothing():
    caller = Caller(subject="x", capabilities=frozenset({"not_a_real_capability"}), is_anonymous=False)
    assert [s.name for s in visible_tools(ALL, caller)] == ["ping"]


def test_caller_may_use_matches_visibility():
    caller = Caller(subject="x", capabilities=frozenset({"read_solar"}), is_anonymous=False)
    assert caller_may_use(PUBLIC, caller) is True
    assert caller_may_use(READ, caller) is True
    assert caller_may_use(CONTROL, caller) is False


def test_anonymous_constant_holds_no_capabilities():
    assert ANONYMOUS.capabilities == frozenset()
    assert ANONYMOUS.is_anonymous is True
    assert ANONYMOUS.subject is None


def test_visible_tools_preserves_input_order():
    caller = Caller(subject="x", capabilities=frozenset({"control_devices", "read_solar"}), is_anonymous=False)
    assert [s.name for s in visible_tools(ALL, caller)] == ["ping", "read_solar", "reboot"]


def test_anonymous_caller_with_capabilities_is_rejected():
    """An anonymous caller holding capabilities is self-contradictory --
    ANONYMOUS is meant to mean zero access."""
    with pytest.raises(ValueError):
        Caller(subject="x", capabilities=frozenset({"read_solar"}), is_anonymous=True)


def test_anonymous_caller_with_no_capabilities_is_fine():
    Caller(subject=None, capabilities=frozenset(), is_anonymous=True)
