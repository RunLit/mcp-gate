def test_public_names_are_importable_from_the_package_root():
    from mcp_gate import (
        ANONYMOUS,
        BearerAuthASGIMiddleware,
        Caller,
        CapabilityMiddleware,
        Gate,
        Identity,
        OpenIdentity,
        StaticTokenIdentity,
        Toolkit,
        asgi_app,
        run_stdio,
    )

    assert Toolkit and Gate and Identity and Caller
    assert ANONYMOUS.is_anonymous
    assert OpenIdentity and StaticTokenIdentity
    assert asgi_app and run_stdio
    assert BearerAuthASGIMiddleware and CapabilityMiddleware
