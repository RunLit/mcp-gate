"""Who is calling, and what they are therefore allowed to see.

Capability checks are deny-by-default: a tool is visible only if it is public
or if the caller explicitly holds its required capability. There is no
wildcard and no implicit inheritance -- a host that wants a superuser to hold
everything passes every capability name explicitly.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from mcp_gate.toolkit import ToolSpec


@dataclass(frozen=True)
class Caller:
    """An authenticated (or anonymous) caller and its granted capabilities."""

    subject: str | None
    capabilities: frozenset[str] = field(default_factory=frozenset)
    is_anonymous: bool = False

    def __post_init__(self) -> None:
        if self.is_anonymous and self.capabilities:
            raise ValueError(
                "Caller(is_anonymous=True) must not carry capabilities -- "
                "an anonymous caller holds zero capabilities by construction."
            )


#: The caller used when no credential was presented, or the credential failed.
ANONYMOUS = Caller(subject=None, capabilities=frozenset(), is_anonymous=True)


def caller_may_use(spec: ToolSpec, caller: Caller) -> bool:
    """True if `caller` is permitted to see and invoke `spec`."""
    if spec.requires is None:
        return True
    return spec.requires in caller.capabilities


def visible_tools(specs: Iterable[ToolSpec], caller: Caller) -> tuple[ToolSpec, ...]:
    """Filter `specs` down to what `caller` may see, preserving input order."""
    return tuple(spec for spec in specs if caller_may_use(spec, caller))
