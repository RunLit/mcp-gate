"""Turning a credential into a Caller.

`resolve` receives the raw bearer token rather than an HTTP request, so one
implementation works for both HTTP and stdio and mcp_gate stays free of any
web framework dependency. Hosts implement this against their own user store --
RAE resolves a hashed token to a User and derives capabilities from its
UserProfile tier.
"""

from __future__ import annotations

import hmac
from collections.abc import Iterable, Mapping
from typing import Protocol, runtime_checkable

from mcp_gate.caller import ANONYMOUS, Caller


@runtime_checkable
class Identity(Protocol):
    """Resolves a raw credential to a Caller. Never raises for a bad token."""

    async def resolve(self, token: str | None) -> Caller: ...


class StaticTokenIdentity:
    """An in-memory token table. Reference implementation and test double.

    Suitable for a single-owner standalone deployment. Anything with real
    users should resolve against a database instead.
    """

    def __init__(self, tokens: Mapping[str, tuple[str, Iterable[str]]]) -> None:
        self._tokens = {
            token: Caller(
                subject=subject,
                capabilities=frozenset(capabilities),
                is_anonymous=False,
            )
            for token, (subject, capabilities) in tokens.items()
        }

    async def resolve(self, token: str | None) -> Caller:
        if not token:
            return ANONYMOUS
        # hmac.compare_digest raises TypeError when comparing `str` values
        # that contain non-ASCII characters. `_extract_bearer_token` decodes
        # the raw Authorization header as latin-1 (not ASCII), so any header
        # byte above 0x7F reaches us here as a non-ASCII str -- a two-byte
        # crafted header would otherwise crash resolve() and, in turn, the
        # ASGI middleware. Compare as bytes instead: latin-1 round-trips
        # every byte value 0-255, matching how the header was decoded, so
        # this can never itself raise on the values we expect to see.
        try:
            token_bytes = token.encode("latin-1")
        except UnicodeEncodeError:
            return ANONYMOUS
        # Compare against every known token so runtime does not depend on
        # which token was supplied, and never short-circuit on first match.
        matched = ANONYMOUS
        for known, caller in self._tokens.items():
            try:
                known_bytes = known.encode("latin-1")
            except UnicodeEncodeError:
                # A host configured a non-latin-1 token table entry -- it can
                # never match a header-derived token anyway, so skip it
                # rather than raising out of resolve().
                continue
            if hmac.compare_digest(token_bytes, known_bytes):
                matched = caller
        return matched


class OpenIdentity:
    """Grants a fixed capability set to every caller, ignoring the token.

    For stdio, where the transport itself is the trust boundary: reaching the
    process already means local filesystem access. Never use over HTTP.
    """

    def __init__(self, capabilities: Iterable[str], subject: str = "local") -> None:
        self._caller = Caller(
            subject=subject,
            capabilities=frozenset(capabilities),
            is_anonymous=False,
        )

    async def resolve(self, token: str | None) -> Caller:
        return self._caller
