import pytest

from mcp_gate.caller import ANONYMOUS
from mcp_gate.identity import OpenIdentity, StaticTokenIdentity

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_valid_token_resolves_to_its_caller():
    identity = StaticTokenIdentity({"secret-abc": ("rnl", ["read_solar", "control_devices"])})
    caller = await identity.resolve("secret-abc")
    assert caller.subject == "rnl"
    assert caller.capabilities == frozenset({"read_solar", "control_devices"})
    assert caller.is_anonymous is False


async def test_unknown_token_resolves_to_anonymous():
    identity = StaticTokenIdentity({"secret-abc": ("rnl", ["read_solar"])})
    assert await identity.resolve("wrong-token") == ANONYMOUS


async def test_missing_token_resolves_to_anonymous():
    identity = StaticTokenIdentity({"secret-abc": ("rnl", ["read_solar"])})
    assert await identity.resolve(None) == ANONYMOUS


async def test_empty_token_resolves_to_anonymous():
    identity = StaticTokenIdentity({"secret-abc": ("rnl", ["read_solar"])})
    assert await identity.resolve("") == ANONYMOUS


async def test_non_ascii_token_resolves_to_anonymous_without_raising():
    """hmac.compare_digest raises TypeError comparing non-ASCII str values.

    _extract_bearer_token decodes the raw Authorization header as latin-1
    (not ASCII), so a header byte above 0x7F reaches resolve() as a
    non-ASCII str -- e.g. b"\\xff" decodes to "\\xff". StaticTokenIdentity
    must swallow this internally (compare as bytes) rather than let
    resolve() raise, per Identity's documented "never raises" contract.
    """
    identity = StaticTokenIdentity({"secret-abc": ("rnl", ["read_solar"])})
    non_ascii_token = b"\xff\xfe".decode("latin-1")
    assert await identity.resolve(non_ascii_token) == ANONYMOUS


async def test_open_identity_grants_its_fixed_capabilities():
    identity = OpenIdentity(["read_printer"], subject="local")
    caller = await identity.resolve(None)
    assert caller.subject == "local"
    assert caller.capabilities == frozenset({"read_printer"})
    assert caller.is_anonymous is False
