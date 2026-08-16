"""Capability-tagged tool registration.

A Toolkit is a passive registry. It records what a tool is called, what it
does, and which capability a caller must hold to use it. It deliberately
knows nothing about users, tiers, or permissions -- resolving a capability
name to an actual permission is the host application's job, which is what
lets one toolkit serve both a standalone deployment and RAE.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolSpec:
    """One registered tool and the capability it demands."""

    name: str
    fn: Callable[..., str]
    requires: str | None
    description: str


class Toolkit:
    """A named group of tools that a host can mount as a unit."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._tools: dict[str, ToolSpec] = {}

    @property
    def tools(self) -> tuple[ToolSpec, ...]:
        return tuple(self._tools.values())

    def tool(
        self,
        *,
        requires: str | None,
        name: str | None = None,
    ) -> Callable[[Callable[..., str]], Callable[..., str]]:
        """Register a function as a tool requiring `requires`.

        `requires=None` marks the tool public -- callable by an
        unauthenticated caller. It is keyword-only and has no default so that
        publishing a tool is always a deliberate act.
        """

        def decorator(fn: Callable[..., str]) -> Callable[..., str]:
            tool_name = name or fn.__name__
            if tool_name in self._tools:
                raise ValueError(
                    f"Tool {tool_name!r} is already registered in toolkit {self.name!r}"
                )
            doc = (fn.__doc__ or "").strip()
            if not doc:
                raise ValueError(
                    f"Tool {tool_name!r} needs a docstring -- it becomes the "
                    "description the model reads."
                )
            self._tools[tool_name] = ToolSpec(
                name=tool_name, fn=fn, requires=requires, description=doc
            )
            return fn

        return decorator

    def prefixed(self, prefix: str) -> "Toolkit":
        """Return a copy of this toolkit with every tool name prefixed.

        Returns a new Toolkit rather than mutating, so the same toolkit object
        can be mounted more than once under different names.
        """
        clone = Toolkit(self.name)
        for spec in self._tools.values():
            new_name = f"{prefix}{spec.name}"
            clone._tools[new_name] = ToolSpec(
                name=new_name,
                fn=spec.fn,
                requires=spec.requires,
                description=spec.description,
            )
        return clone
