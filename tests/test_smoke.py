def test_sdk_v2_is_installed():
    from importlib.metadata import version

    from mcp.server import MCPServer

    installed = version("mcp")
    major = int(installed.split(".")[0])
    assert major >= 2, f"mcp-gate requires SDK v2, found {installed}"
    assert MCPServer is not None


def test_package_imports():
    import mcp_gate

    assert mcp_gate is not None
