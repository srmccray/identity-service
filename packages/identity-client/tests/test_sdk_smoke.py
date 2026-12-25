"""Smoke test for the identity-client public package frontdoor (ADR-0003)."""

import identity_client


def test_identity_client_package_version_and_exports() -> None:
    assert identity_client.__version__ == "0.4.0"
    for name in (
        "BFFConfig",
        "BFFUserResponse",
        "ReloadingKeyRing",
        "SiteKeyRing",
        "build_bff_router",
        "build_site_key_ring_source",
        "clear_bff_session_cookies",
        "create_bff_principal_dependency",
        "mint_site_token",
        "set_bff_session_cookies",
        "verify_site_token",
    ):
        assert hasattr(identity_client, name), f"Missing export {name}"
